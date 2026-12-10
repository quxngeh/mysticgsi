/*
 * Software stand-in for OnePlus' vendor.oplus.hardware.cryptoeng.ICryptoeng.
 *
 * ColorOS keeps the privacy password (app lock, hidden apps, Private Safe) in
 * RPMB through the cryptoeng TA. The a52sxq vendor has no such HAL, so every
 * PMS command came back empty and the privacy password could never be set.
 *
 * This binder speaks the same AIDL wire format and answers the PMS command
 * family (4000-4008) from a file in /data/system. Every other command gets
 * null, which is exactly what callers saw before (no service at all).
 *
 * It does not extend ICryptoeng.Stub: the generated Stub marks itself
 * VINTF-stable, and servicemanager refuses to register a VINTF binder that no
 * vendor manifest declares.
 */
package com.android.server.a52sxq;

import android.os.Binder;
import android.os.IBinder;
import android.os.Looper;
import android.os.Parcel;
import android.os.RemoteException;
import android.os.SystemClock;
import android.util.AtomicFile;
import android.util.Log;

import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.lang.reflect.Method;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;

public final class A52sxqCryptoengService extends Binder {
    private static final String TAG = "A52sxqCryptoeng";

    public static final String DESCRIPTOR = "vendor.oplus.hardware.cryptoeng.ICryptoeng";
    public static final String SERVICE_NAME = DESCRIPTOR + "/default";
    private static final String HASH = "765136eb397eb5b85ee1e089d8fec72c15e266b3";
    private static final int VERSION = 1;

    private static final int TX_INVOKE = IBinder.FIRST_CALL_TRANSACTION; // 1
    private static final int TX_GET_HASH = 16777214;
    private static final int TX_GET_VERSION = 16777215;

    private static final String DEFAULT_STORE = "/data/system/a52sxq_privacy_pwd.bin";

    // Method codes (com.oplus.settings.privacy.sdk.MethodType)
    private static final int PMS_ENROLL = 4001;
    private static final int PMS_VERIFY = 4002;
    private static final int PMS_MODIFY = 4003;
    private static final int PMS_DELETE = 4004;
    private static final int PMS_GET_INFO = 4005;
    private static final int PMS_REQUEST_ENCRYPT_DATA = 4006;
    private static final int PMS_RESET_ALL_DATA = 4007;

    // Parameter codes (MethodParamType)
    private static final int P_TYPE = 201;
    private static final int P_PWD_INFO = 202;
    private static final int P_SECURE_INFO_BUFFER = 203;
    private static final int P_VERIFY_TYPE = 204;
    private static final int P_VERIFY_BUFFER = 205;
    private static final int P_CHALLENGE = 206;
    private static final int P_INFO_TYPE = 207;
    private static final int P_INFO_BUFFER = 208;
    private static final int P_HANDLER = 209;
    private static final int P_PWD_TYPE = 210;
    private static final int P_PWD_RETRY_LEFT = 211;
    private static final int P_PWD_LOCK_LEFT = 212;
    private static final int P_HIDE_EMAIL = 217;
    private static final int P_SQ_RETRY_LEFT = 219;
    private static final int P_SQ_LOCK_LEFT = 220;

    // Verify / info kinds (PrivacyPasswordController.PMS_VERIFY_*)
    private static final int KIND_PWD = 1;
    private static final int KIND_SECURE_QUESTION = 2;
    private static final int KIND_EMAIL = 4;
    private static final int KIND_EMAIL_EX1 = 10;

    private static final int RESULT_OK = 0;
    private static final int RESULT_FAIL = 1;

    private static final int MAX_RETRIES = 5;
    private static final long BASE_LOCK_MS = 30_000L;
    private static final long MAX_LOCK_MS = 3_600_000L;
    private static final long CHALLENGE_TTL_MS = 10 * 60_000L;
    private static final int HANDLER_LEN = 8;
    private static final int CHALLENGE_LEN = 64;

    /** One password system (1 = privacy password, 2 = screen-lock reset). */
    private static final class Slot {
        int pwdType;               // 0 = not set
        byte[] pwdInfo;            // SHA-256(password), as sent by the client
        byte[] handler;            // random salt the client mixes into verify
        byte[] answer;             // SHA-256(security answer)
        String email = "";
        int retryLeft = MAX_RETRIES;
        long lockUntil;            // wall clock ms
        int lockCount;
        int sqRetryLeft = MAX_RETRIES;
        long sqLockUntil;
        int sqLockCount;
        // In memory only.
        byte[] challenge;
        long challengeUntil;       // elapsedRealtime ms
    }

    private final Map<Integer, Slot> mSlots = new HashMap<>();
    private final AtomicFile mFile;
    private final SecureRandom mRandom = new SecureRandom();

    public A52sxqCryptoengService(String path) {
        attachInterface(null, DESCRIPTOR);
        mFile = new AtomicFile(new File(path));
        load();
    }

    private static boolean sRegistered;

    /** Registers the service once; called from system_server. Never throws. */
    public static synchronized void register() {
        if (sRegistered) return;
        sRegistered = true;
        try {
            addService(SERVICE_NAME, new A52sxqCryptoengService(DEFAULT_STORE));
            Log.i(TAG, "registered " + SERVICE_NAME);
        } catch (Throwable t) {
            Log.e(TAG, "register failed", t);
        }
    }

    private static void addService(String name, IBinder binder) throws Exception {
        Class<?> sm = Class.forName("android.os.ServiceManager");
        Method m = sm.getMethod("addService", String.class, IBinder.class);
        m.invoke(null, name, binder);
    }

    /** Stand-alone entry for live testing: app_process ... A52sxqCryptoengService [path] */
    public static void main(String[] args) throws Exception {
        Looper.prepareMainLooper();
        String path = args.length > 0 ? args[0] : DEFAULT_STORE;
        addService(SERVICE_NAME, new A52sxqCryptoengService(path));
        System.out.println("registered " + SERVICE_NAME + " store=" + path);
        Looper.loop();
    }

    // ---- Binder ------------------------------------------------------------

    @Override
    protected boolean onTransact(int code, Parcel data, Parcel reply, int flags)
            throws RemoteException {
        switch (code) {
            case INTERFACE_TRANSACTION:
                reply.writeString(DESCRIPTOR);
                return true;
            case TX_GET_VERSION:
                data.enforceInterface(DESCRIPTOR);
                reply.writeNoException();
                reply.writeInt(VERSION);
                return true;
            case TX_GET_HASH:
                data.enforceInterface(DESCRIPTOR);
                reply.writeNoException();
                reply.writeString(HASH);
                return true;
            case TX_INVOKE: {
                data.enforceInterface(DESCRIPTOR);
                byte[] in = data.createByteArray();
                byte[] out;
                try {
                    out = invoke(in, Binder.getCallingUid());
                } catch (Throwable t) {
                    Log.e(TAG, "invoke failed", t);
                    out = null;
                }
                reply.writeNoException();
                reply.writeByteArray(out);
                return true;
            }
            default:
                return super.onTransact(code, data, reply, flags);
        }
    }

    // ---- Protocol ----------------------------------------------------------

    private byte[] invoke(byte[] in, int uid) throws IOException {
        if (in == null || in.length < 12) return null;
        ByteBuffer b = ByteBuffer.wrap(in);
        int method = b.getInt();
        if (method < 4000 || method > 4008) return null; // not ours: as before
        int appId = uid % 100000;
        if (appId != 1000 && appId != 0) {
            Log.w(TAG, "uid " + uid + " denied method " + method);
            return result(method, RESULT_FAIL, null);
        }
        b.getInt(); // buffer size hint
        int n = b.getInt();
        Map<Integer, byte[]> p = new HashMap<>();
        for (int i = 0; i < n && b.remaining() >= 8; i++) {
            int type = b.getInt();
            int len = b.getInt();
            if (len < 0 || len > b.remaining()) break;
            byte[] v = new byte[len];
            b.get(v);
            p.put(type, v);
        }
        int sys = intParam(p, P_TYPE, 1);
        synchronized (mSlots) {
            Slot s = slot(sys);
            switch (method) {
                case PMS_ENROLL: return enroll(s, p);
                case PMS_VERIFY: return verify(s, p);
                case PMS_MODIFY: return modify(s, p);
                case PMS_DELETE: return delete(s, sys, p);
                case PMS_GET_INFO: return getInfo(s, p);
                case PMS_RESET_ALL_DATA:
                    mSlots.remove(sys);
                    save();
                    Log.i(TAG, "reset all data, type " + sys);
                    return result(method, RESULT_OK, null);
                case PMS_REQUEST_ENCRYPT_DATA: // server-side email/account reset
                default:
                    return result(method, RESULT_FAIL, null);
            }
        }
    }

    private byte[] enroll(Slot s, Map<Integer, byte[]> p) throws IOException {
        byte[] pwd = p.get(P_PWD_INFO);
        int type = intParam(p, P_PWD_TYPE, 0);
        if (s.pwdType != 0 || pwd == null || pwd.length != 32 || type < 1 || type > 5) {
            Log.w(TAG, "enroll rejected (set=" + (s.pwdType != 0) + ", type=" + type + ")");
            return result(PMS_ENROLL, RESULT_FAIL, null);
        }
        byte[] answer = null;
        StringBuilder email = new StringBuilder();
        byte[] info = p.get(P_SECURE_INFO_BUFFER);
        if (info != null) {
            ByteBuffer b = ByteBuffer.wrap(info);
            while (b.remaining() >= 8 + 32) {
                int kind = b.getInt();
                int len = Math.max(0, Math.min(32, b.getInt()));
                byte[] v = new byte[32];
                b.get(v);
                if (kind == KIND_SECURE_QUESTION) {
                    answer = Arrays.copyOf(v, 32);
                } else if (kind == KIND_EMAIL || kind == KIND_EMAIL_EX1) {
                    email.append(new String(v, 0, len, StandardCharsets.UTF_8));
                }
            }
        }
        s.pwdType = type;
        s.pwdInfo = pwd.clone();
        s.handler = random(HANDLER_LEN);
        s.answer = answer;
        s.email = email.toString();
        s.retryLeft = MAX_RETRIES;
        s.lockUntil = 0;
        s.lockCount = 0;
        s.sqRetryLeft = MAX_RETRIES;
        s.sqLockUntil = 0;
        s.sqLockCount = 0;
        save();
        Log.i(TAG, "enrolled type " + type + (answer != null ? " +answer" : "")
                + (s.email.isEmpty() ? "" : " +email"));
        return result(PMS_ENROLL, RESULT_OK, params(P_HANDLER, s.handler));
    }

    private byte[] verify(Slot s, Map<Integer, byte[]> p) throws IOException {
        int kind = intParam(p, P_VERIFY_TYPE, 0);
        byte[] buf = p.get(P_VERIFY_BUFFER);
        if (s.pwdType == 0 || buf == null) return result(PMS_VERIFY, RESULT_FAIL, null);
        long now = System.currentTimeMillis();
        boolean ok;
        if (kind == KIND_PWD) {
            if (now < s.lockUntil) return result(PMS_VERIFY, RESULT_FAIL, null);
            ok = MessageDigest.isEqual(buf, sha256(concat(s.pwdInfo, s.handler)));
            if (ok) {
                s.retryLeft = MAX_RETRIES;
                s.lockCount = 0;
            } else if (--s.retryLeft <= 0) {
                s.lockUntil = now + lockMs(s.lockCount++);
                s.retryLeft = MAX_RETRIES;
            }
        } else if (kind == KIND_SECURE_QUESTION) {
            if (s.answer == null || now < s.sqLockUntil) {
                return result(PMS_VERIFY, RESULT_FAIL, null);
            }
            ok = MessageDigest.isEqual(buf, s.answer);
            if (ok) {
                s.sqRetryLeft = MAX_RETRIES;
                s.sqLockCount = 0;
            } else if (--s.sqRetryLeft <= 0) {
                s.sqLockUntil = now + lockMs(s.sqLockCount++);
                s.sqRetryLeft = MAX_RETRIES;
            }
        } else {
            // Account / email / token resets need OnePlus' servers.
            return result(PMS_VERIFY, RESULT_FAIL, null);
        }
        save();
        if (!ok) {
            Log.w(TAG, "verify failed, kind " + kind);
            return result(PMS_VERIFY, RESULT_FAIL, null);
        }
        s.challenge = random(CHALLENGE_LEN);
        s.challengeUntil = SystemClock.elapsedRealtime() + CHALLENGE_TTL_MS;
        return result(PMS_VERIFY, RESULT_OK, params(P_CHALLENGE, s.challenge));
    }

    private byte[] modify(Slot s, Map<Integer, byte[]> p) throws IOException {
        if (!challengeOk(s, p.get(P_CHALLENGE))) return result(PMS_MODIFY, RESULT_FAIL, null);
        int infoType = intParam(p, P_INFO_TYPE, 0);
        byte[] buf = p.get(P_INFO_BUFFER);
        if (buf == null) return result(PMS_MODIFY, RESULT_FAIL, null);
        byte[] out = null;
        if (infoType == KIND_PWD) {
            int type = intParam(p, P_PWD_TYPE, 0);
            if (buf.length != 32 || type < 1 || type > 5) {
                return result(PMS_MODIFY, RESULT_FAIL, null);
            }
            s.pwdType = type;
            s.pwdInfo = buf.clone();
            s.handler = random(HANDLER_LEN);
            s.retryLeft = MAX_RETRIES;
            s.lockUntil = 0;
            s.lockCount = 0;
            out = params(P_HANDLER, s.handler);
        } else if (infoType == KIND_SECURE_QUESTION) {
            if (buf.length != 32) return result(PMS_MODIFY, RESULT_FAIL, null);
            s.answer = buf.clone();
            s.sqRetryLeft = MAX_RETRIES;
            s.sqLockUntil = 0;
            s.sqLockCount = 0;
        } else if (infoType == KIND_EMAIL) {
            s.email = new String(buf, StandardCharsets.UTF_8);
        } else {
            return result(PMS_MODIFY, RESULT_FAIL, null);
        }
        save();
        Log.i(TAG, "modified info type " + infoType);
        return result(PMS_MODIFY, RESULT_OK, out);
    }

    private byte[] delete(Slot s, int sys, Map<Integer, byte[]> p) throws IOException {
        if (!challengeOk(s, p.get(P_CHALLENGE))) return result(PMS_DELETE, RESULT_FAIL, null);
        mSlots.remove(sys);
        save();
        Log.i(TAG, "deleted type " + sys);
        return result(PMS_DELETE, RESULT_OK, null);
    }

    private byte[] getInfo(Slot s, Map<Integer, byte[]> p) throws IOException {
        long now = System.currentTimeMillis();
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        int count = 0;
        count += param(o, P_PWD_TYPE, intBytes(s.pwdType));
        if (s.pwdType != 0) {
            count += param(o, P_HANDLER, s.handler);
            count += param(o, P_PWD_RETRY_LEFT, intBytes(s.retryLeft));
            count += param(o, P_PWD_LOCK_LEFT, intBytes(secondsLeft(s.lockUntil, now)));
            count += param(o, P_SQ_RETRY_LEFT, intBytes(s.sqRetryLeft));
            count += param(o, P_SQ_LOCK_LEFT, intBytes(secondsLeft(s.sqLockUntil, now)));
            if (!s.email.isEmpty()) {
                boolean hide = intParam(p, P_HIDE_EMAIL, 1) != 0;
                String e = hide ? maskEmail(s.email) : s.email;
                count += param(o, P_HIDE_EMAIL, e.getBytes(StandardCharsets.UTF_8));
            }
        }
        return result(PMS_GET_INFO, RESULT_OK, count, o.toByteArray());
    }

    // ---- Helpers -----------------------------------------------------------

    private boolean challengeOk(Slot s, byte[] c) {
        boolean ok = s.pwdType != 0 && s.challenge != null && c != null
                && SystemClock.elapsedRealtime() < s.challengeUntil
                && MessageDigest.isEqual(c, s.challenge);
        if (!ok) Log.w(TAG, "challenge rejected");
        return ok;
    }

    private Slot slot(int sys) {
        Slot s = mSlots.get(sys);
        if (s == null) {
            s = new Slot();
            mSlots.put(sys, s);
        }
        return s;
    }

    private static long lockMs(int count) {
        return Math.min(MAX_LOCK_MS, BASE_LOCK_MS << Math.min(count, 10));
    }

    private static int secondsLeft(long until, long now) {
        return until > now ? (int) ((until - now + 999) / 1000) : 0;
    }

    private static String maskEmail(String e) {
        int at = e.indexOf('@');
        if (at <= 0) return "****";
        String user = e.substring(0, at);
        String keep = user.substring(0, Math.min(2, user.length()));
        return keep + "****" + e.substring(at);
    }

    private static int intParam(Map<Integer, byte[]> p, int key, int def) {
        byte[] v = p.get(key);
        return v != null && v.length >= 4 ? ByteBuffer.wrap(v).getInt() : def;
    }

    private static byte[] intBytes(int v) {
        return ByteBuffer.allocate(4).putInt(v).array();
    }

    private static int param(ByteArrayOutputStream o, int type, byte[] v) throws IOException {
        if (v == null || v.length == 0) return 0; // the client parser can't skip empty values
        DataOutputStream d = new DataOutputStream(o);
        d.writeInt(type);
        d.writeInt(v.length);
        d.write(v);
        return 1;
    }

    private static byte[] params(int type, byte[] v) throws IOException {
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        param(o, type, v);
        return o.toByteArray();
    }

    private static byte[] result(int method, int code, byte[] oneParam) throws IOException {
        int count = oneParam == null || oneParam.length == 0 ? 0 : 1;
        return result(method, code, count, oneParam);
    }

    private static byte[] result(int method, int code, int count, byte[] body) throws IOException {
        ByteArrayOutputStream o = new ByteArrayOutputStream();
        DataOutputStream d = new DataOutputStream(o);
        d.writeInt(method);
        d.writeInt(code);
        d.writeInt(count);
        if (body != null) d.write(body);
        return o.toByteArray();
    }

    private byte[] random(int n) {
        byte[] r = new byte[n];
        mRandom.nextBytes(r);
        return r;
    }

    private static byte[] concat(byte[] a, byte[] b) {
        byte[] r = Arrays.copyOf(a, a.length + b.length);
        System.arraycopy(b, 0, r, a.length, b.length);
        return r;
    }

    private static byte[] sha256(byte[] in) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(in);
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    // ---- Storage -----------------------------------------------------------

    private static final int STORE_VERSION = 1;

    private void load() {
        try (FileInputStream f = mFile.openRead()) {
            DataInputStream d = new DataInputStream(f);
            if (d.readInt() != STORE_VERSION) return;
            int n = d.readInt();
            for (int i = 0; i < n; i++) {
                int sys = d.readInt();
                Slot s = new Slot();
                s.pwdType = d.readInt();
                s.pwdInfo = readBytes(d);
                s.handler = readBytes(d);
                s.answer = readBytes(d);
                s.email = d.readUTF();
                s.retryLeft = d.readInt();
                s.lockUntil = d.readLong();
                s.lockCount = d.readInt();
                s.sqRetryLeft = d.readInt();
                s.sqLockUntil = d.readLong();
                s.sqLockCount = d.readInt();
                if (s.pwdType != 0 && s.pwdInfo != null && s.handler != null) {
                    mSlots.put(sys, s);
                }
            }
        } catch (java.io.FileNotFoundException e) {
            // nothing stored yet
        } catch (IOException e) {
            Log.e(TAG, "load failed", e);
        }
    }

    private void save() throws IOException {
        FileOutputStream f = mFile.startWrite();
        try {
            DataOutputStream d = new DataOutputStream(f);
            int n = 0;
            for (Slot s : mSlots.values()) if (s.pwdType != 0) n++;
            d.writeInt(STORE_VERSION);
            d.writeInt(n);
            for (Map.Entry<Integer, Slot> e : mSlots.entrySet()) {
                Slot s = e.getValue();
                if (s.pwdType == 0) continue;
                d.writeInt(e.getKey());
                d.writeInt(s.pwdType);
                writeBytes(d, s.pwdInfo);
                writeBytes(d, s.handler);
                writeBytes(d, s.answer);
                d.writeUTF(s.email);
                d.writeInt(s.retryLeft);
                d.writeLong(s.lockUntil);
                d.writeInt(s.lockCount);
                d.writeInt(s.sqRetryLeft);
                d.writeLong(s.sqLockUntil);
                d.writeInt(s.sqLockCount);
            }
            d.flush();
            mFile.finishWrite(f);
        } catch (IOException e) {
            mFile.failWrite(f);
            throw e;
        }
    }

    private static byte[] readBytes(DataInputStream d) throws IOException {
        int n = d.readInt();
        if (n < 0) return null;
        byte[] v = new byte[n];
        d.readFully(v);
        return v;
    }

    private static void writeBytes(DataOutputStream d, byte[] v) throws IOException {
        if (v == null) {
            d.writeInt(-1);
        } else {
            d.writeInt(v.length);
            d.write(v);
        }
    }
}
