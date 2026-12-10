.class public final Lcom/android/server/a52sxq/A52sxqCryptoengService;
.super Landroid/os/Binder;
.source "A52sxqCryptoengService.java"


# annotations
.annotation system Ldalvik/annotation/MemberClasses;
    value = {
        Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;
    }
.end annotation


# static fields
.field private static final BASE_LOCK_MS:J = 0x7530L

.field private static final CHALLENGE_LEN:I = 0x40

.field private static final CHALLENGE_TTL_MS:J = 0x927c0L

.field private static final DEFAULT_STORE:Ljava/lang/String; = "/data/system/a52sxq_privacy_pwd.bin"

.field public static final DESCRIPTOR:Ljava/lang/String; = "vendor.oplus.hardware.cryptoeng.ICryptoeng"

.field private static final HANDLER_LEN:I = 0x8

.field private static final HASH:Ljava/lang/String; = "765136eb397eb5b85ee1e089d8fec72c15e266b3"

.field private static final KIND_EMAIL:I = 0x4

.field private static final KIND_EMAIL_EX1:I = 0xa

.field private static final KIND_PWD:I = 0x1

.field private static final KIND_SECURE_QUESTION:I = 0x2

.field private static final MAX_LOCK_MS:J = 0x36ee80L

.field private static final MAX_RETRIES:I = 0x5

.field private static final PMS_DELETE:I = 0xfa4

.field private static final PMS_ENROLL:I = 0xfa1

.field private static final PMS_GET_INFO:I = 0xfa5

.field private static final PMS_MODIFY:I = 0xfa3

.field private static final PMS_REQUEST_ENCRYPT_DATA:I = 0xfa6

.field private static final PMS_RESET_ALL_DATA:I = 0xfa7

.field private static final PMS_VERIFY:I = 0xfa2

.field private static final P_CHALLENGE:I = 0xce

.field private static final P_HANDLER:I = 0xd1

.field private static final P_HIDE_EMAIL:I = 0xd9

.field private static final P_INFO_BUFFER:I = 0xd0

.field private static final P_INFO_TYPE:I = 0xcf

.field private static final P_PWD_INFO:I = 0xca

.field private static final P_PWD_LOCK_LEFT:I = 0xd4

.field private static final P_PWD_RETRY_LEFT:I = 0xd3

.field private static final P_PWD_TYPE:I = 0xd2

.field private static final P_SECURE_INFO_BUFFER:I = 0xcb

.field private static final P_SQ_LOCK_LEFT:I = 0xdc

.field private static final P_SQ_RETRY_LEFT:I = 0xdb

.field private static final P_TYPE:I = 0xc9

.field private static final P_VERIFY_BUFFER:I = 0xcd

.field private static final P_VERIFY_TYPE:I = 0xcc

.field private static final RESULT_FAIL:I = 0x1

.field private static final RESULT_OK:I = 0x0

.field public static final SERVICE_NAME:Ljava/lang/String; = "vendor.oplus.hardware.cryptoeng.ICryptoeng/default"

.field private static final STORE_VERSION:I = 0x1

.field private static final TAG:Ljava/lang/String; = "A52sxqCryptoeng"

.field private static final TX_GET_HASH:I = 0xfffffe

.field private static final TX_GET_VERSION:I = 0xffffff

.field private static final TX_INVOKE:I = 0x1

.field private static final VERSION:I = 0x1

.field private static sRegistered:Z


# instance fields
.field private final mFile:Landroid/util/AtomicFile;

.field private final mRandom:Ljava/security/SecureRandom;

.field private final mSlots:Ljava/util/Map;
    .annotation system Ldalvik/annotation/Signature;
        value = {
            "Ljava/util/Map<",
            "Ljava/lang/Integer;",
            "Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;",
            ">;"
        }
    .end annotation
.end field


# direct methods
.method public constructor <init>(Ljava/lang/String;)V
    .locals 2

    .line 121
    invoke-direct {p0}, Landroid/os/Binder;-><init>()V

    .line 117
    new-instance v0, Ljava/util/HashMap;

    invoke-direct {v0}, Ljava/util/HashMap;-><init>()V

    iput-object v0, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mSlots:Ljava/util/Map;

    .line 119
    new-instance v0, Ljava/security/SecureRandom;

    invoke-direct {v0}, Ljava/security/SecureRandom;-><init>()V

    iput-object v0, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mRandom:Ljava/security/SecureRandom;

    .line 122
    const/4 v0, 0x0

    const-string v1, "vendor.oplus.hardware.cryptoeng.ICryptoeng"

    invoke-virtual {p0, v0, v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->attachInterface(Landroid/os/IInterface;Ljava/lang/String;)V

    .line 123
    new-instance v0, Landroid/util/AtomicFile;

    new-instance v1, Ljava/io/File;

    invoke-direct {v1, p1}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-direct {v0, v1}, Landroid/util/AtomicFile;-><init>(Ljava/io/File;)V

    iput-object v0, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mFile:Landroid/util/AtomicFile;

    .line 124
    invoke-direct {p0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->load()V

    .line 125
    return-void
.end method

.method private static addService(Ljava/lang/String;Landroid/os/IBinder;)V
    .locals 4
    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/lang/Exception;
        }
    .end annotation

    .line 142
    const-string v0, "android.os.ServiceManager"

    invoke-static {v0}, Ljava/lang/Class;->forName(Ljava/lang/String;)Ljava/lang/Class;

    move-result-object v0

    .line 143
    const/4 v1, 0x2

    new-array v1, v1, [Ljava/lang/Class;

    const/4 v2, 0x0

    const-class v3, Ljava/lang/String;

    aput-object v3, v1, v2

    const/4 v2, 0x1

    const-class v3, Landroid/os/IBinder;

    aput-object v3, v1, v2

    const-string v2, "addService"

    invoke-virtual {v0, v2, v1}, Ljava/lang/Class;->getMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;

    move-result-object v0

    .line 144
    const/4 v1, 0x0

    filled-new-array {p0, p1}, [Ljava/lang/Object;

    move-result-object p0

    invoke-virtual {v0, v1, p0}, Ljava/lang/reflect/Method;->invoke(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;

    .line 145
    return-void
.end method

.method private challengeOk(Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;[B)Z
    .locals 4

    .line 386
    iget v0, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdType:I

    if-eqz v0, :cond_0

    iget-object v0, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->challenge:[B

    if-eqz v0, :cond_0

    if-eqz p2, :cond_0

    .line 387
    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v0

    iget-wide v2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->challengeUntil:J

    cmp-long v0, v0, v2

    if-gez v0, :cond_0

    iget-object p1, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->challenge:[B

    .line 388
    invoke-static {p2, p1}, Ljava/security/MessageDigest;->isEqual([B[B)Z

    move-result p1

    if-eqz p1, :cond_0

    const/4 p1, 0x1

    goto :goto_0

    :cond_0
    const/4 p1, 0x0

    .line 389
    :goto_0
    if-nez p1, :cond_1

    const-string p2, "A52sxqCryptoeng"

    const-string v0, "challenge rejected"

    invoke-static {p2, v0}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;)I

    .line 390
    :cond_1
    return p1
.end method

.method private static concat([B[B)[B
    .locals 3

    .line 464
    array-length v0, p0

    array-length v1, p1

    add-int/2addr v0, v1

    invoke-static {p0, v0}, Ljava/util/Arrays;->copyOf([BI)[B

    move-result-object v0

    .line 465
    array-length p0, p0

    array-length v1, p1

    const/4 v2, 0x0

    invoke-static {p1, v2, v0, p0, v1}, Ljava/lang/System;->arraycopy(Ljava/lang/Object;ILjava/lang/Object;II)V

    .line 466
    return-object v0
.end method

.method private delete(Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;ILjava/util/Map;)[B
    .locals 2
    .annotation system Ldalvik/annotation/Signature;
        value = {
            "(",
            "Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;",
            "I",
            "Ljava/util/Map<",
            "Ljava/lang/Integer;",
            "[B>;)[B"
        }
    .end annotation

    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/io/IOException;
        }
    .end annotation

    .line 356
    const/16 v0, 0xce

    invoke-static {v0}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object v0

    invoke-interface {p3, v0}, Ljava/util/Map;->get(Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object p3

    check-cast p3, [B

    invoke-direct {p0, p1, p3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->challengeOk(Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;[B)Z

    move-result p1

    const/4 p3, 0x0

    const/16 v0, 0xfa4

    if-nez p1, :cond_0

    const/4 p1, 0x1

    invoke-static {v0, p1, p3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1

    .line 357
    :cond_0
    iget-object p1, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mSlots:Ljava/util/Map;

    invoke-static {p2}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object v1

    invoke-interface {p1, v1}, Ljava/util/Map;->remove(Ljava/lang/Object;)Ljava/lang/Object;

    .line 358
    invoke-direct {p0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->save()V

    .line 359
    new-instance p1, Ljava/lang/StringBuilder;

    invoke-direct {p1}, Ljava/lang/StringBuilder;-><init>()V

    const-string v1, "deleted type "

    invoke-virtual {p1, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p1

    invoke-virtual {p1, p2}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object p1

    invoke-virtual {p1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p1

    const-string p2, "A52sxqCryptoeng"

    invoke-static {p2, p1}, Landroid/util/Log;->i(Ljava/lang/String;Ljava/lang/String;)I

    .line 360
    const/4 p1, 0x0

    invoke-static {v0, p1, p3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1
.end method

.method private enroll(Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;Ljava/util/Map;)[B
    .locals 13
    .annotation system Ldalvik/annotation/Signature;
        value = {
            "(",
            "Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;",
            "Ljava/util/Map<",
            "Ljava/lang/Integer;",
            "[B>;)[B"
        }
    .end annotation

    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/io/IOException;
        }
    .end annotation

    .line 239
    const/16 v0, 0xca

    invoke-static {v0}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object v0

    invoke-interface {p2, v0}, Ljava/util/Map;->get(Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, [B

    .line 240
    const/16 v1, 0xd2

    const/4 v2, 0x0

    invoke-static {p2, v1, v2}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->intParam(Ljava/util/Map;II)I

    move-result v1

    .line 241
    iget v3, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdType:I

    const/4 v4, 0x0

    const/16 v5, 0xfa1

    const-string v6, "A52sxqCryptoeng"

    const/4 v7, 0x1

    if-nez v3, :cond_7

    if-eqz v0, :cond_7

    array-length v3, v0

    const/16 v8, 0x20

    if-ne v3, v8, :cond_7

    if-lt v1, v7, :cond_7

    const/4 v3, 0x5

    if-le v1, v3, :cond_0

    goto/16 :goto_4

    .line 245
    :cond_0
    nop

    .line 246
    new-instance v7, Ljava/lang/StringBuilder;

    invoke-direct {v7}, Ljava/lang/StringBuilder;-><init>()V

    .line 247
    const/16 v9, 0xcb

    invoke-static {v9}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object v9

    invoke-interface {p2, v9}, Ljava/util/Map;->get(Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object p2

    check-cast p2, [B

    .line 248
    if-eqz p2, :cond_4

    .line 249
    invoke-static {p2}, Ljava/nio/ByteBuffer;->wrap([B)Ljava/nio/ByteBuffer;

    move-result-object p2

    .line 250
    :goto_0
    invoke-virtual {p2}, Ljava/nio/ByteBuffer;->remaining()I

    move-result v9

    const/16 v10, 0x28

    if-lt v9, v10, :cond_4

    .line 251
    invoke-virtual {p2}, Ljava/nio/ByteBuffer;->getInt()I

    move-result v9

    .line 252
    invoke-virtual {p2}, Ljava/nio/ByteBuffer;->getInt()I

    move-result v10

    invoke-static {v8, v10}, Ljava/lang/Math;->min(II)I

    move-result v10

    invoke-static {v2, v10}, Ljava/lang/Math;->max(II)I

    move-result v10

    .line 253
    new-array v11, v8, [B

    .line 254
    invoke-virtual {p2, v11}, Ljava/nio/ByteBuffer;->get([B)Ljava/nio/ByteBuffer;

    .line 255
    const/4 v12, 0x2

    if-ne v9, v12, :cond_1

    .line 256
    invoke-static {v11, v8}, Ljava/util/Arrays;->copyOf([BI)[B

    move-result-object v4

    goto :goto_1

    .line 257
    :cond_1
    const/4 v12, 0x4

    if-eq v9, v12, :cond_2

    const/16 v12, 0xa

    if-ne v9, v12, :cond_3

    .line 258
    :cond_2
    new-instance v9, Ljava/lang/String;

    sget-object v12, Ljava/nio/charset/StandardCharsets;->UTF_8:Ljava/nio/charset/Charset;

    invoke-direct {v9, v11, v2, v10, v12}, Ljava/lang/String;-><init>([BIILjava/nio/charset/Charset;)V

    invoke-virtual {v7, v9}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    .line 260
    :cond_3
    :goto_1
    goto :goto_0

    .line 262
    :cond_4
    iput v1, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdType:I

    .line 263
    invoke-virtual {v0}, [B->clone()Ljava/lang/Object;

    move-result-object p2

    check-cast p2, [B

    iput-object p2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdInfo:[B

    .line 264
    const/16 p2, 0x8

    invoke-direct {p0, p2}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->random(I)[B

    move-result-object p2

    iput-object p2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->handler:[B

    .line 265
    iput-object v4, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->answer:[B

    .line 266
    invoke-virtual {v7}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p2

    iput-object p2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->email:Ljava/lang/String;

    .line 267
    iput v3, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->retryLeft:I

    .line 268
    const-wide/16 v7, 0x0

    iput-wide v7, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockUntil:J

    .line 269
    iput v2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockCount:I

    .line 270
    iput v3, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqRetryLeft:I

    .line 271
    iput-wide v7, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockUntil:J

    .line 272
    iput v2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockCount:I

    .line 273
    invoke-direct {p0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->save()V

    .line 274
    const-string p2, ""

    if-eqz v4, :cond_5

    const-string v0, " +answer"

    goto :goto_2

    :cond_5
    move-object v0, p2

    .line 275
    :goto_2
    iget-object v3, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->email:Ljava/lang/String;

    invoke-virtual {v3}, Ljava/lang/String;->isEmpty()Z

    move-result v3

    if-eqz v3, :cond_6

    goto :goto_3

    :cond_6
    const-string p2, " +email"

    :goto_3
    new-instance v3, Ljava/lang/StringBuilder;

    invoke-direct {v3}, Ljava/lang/StringBuilder;-><init>()V

    const-string v4, "enrolled type "

    invoke-virtual {v3, v4}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v3

    invoke-virtual {v3, v1}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1, v0}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v0

    invoke-virtual {v0, p2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p2

    invoke-virtual {p2}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p2

    .line 274
    invoke-static {v6, p2}, Landroid/util/Log;->i(Ljava/lang/String;Ljava/lang/String;)I

    .line 276
    const/16 p2, 0xd1

    iget-object p1, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->handler:[B

    invoke-static {p2, p1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->params(I[B)[B

    move-result-object p1

    invoke-static {v5, v2, p1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1

    .line 242
    :cond_7
    :goto_4
    iget p1, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdType:I

    if-eqz p1, :cond_8

    move v2, v7

    :cond_8
    new-instance p1, Ljava/lang/StringBuilder;

    invoke-direct {p1}, Ljava/lang/StringBuilder;-><init>()V

    const-string p2, "enroll rejected (set="

    invoke-virtual {p1, p2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p1

    invoke-virtual {p1, v2}, Ljava/lang/StringBuilder;->append(Z)Ljava/lang/StringBuilder;

    move-result-object p1

    const-string p2, ", type="

    invoke-virtual {p1, p2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p1

    invoke-virtual {p1, v1}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object p1

    const-string p2, ")"

    invoke-virtual {p1, p2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p1

    invoke-virtual {p1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p1

    invoke-static {v6, p1}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;)I

    .line 243
    invoke-static {v5, v7, v4}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1
.end method

.method private getInfo(Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;Ljava/util/Map;)[B
    .locals 7
    .annotation system Ldalvik/annotation/Signature;
        value = {
            "(",
            "Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;",
            "Ljava/util/Map<",
            "Ljava/lang/Integer;",
            "[B>;)[B"
        }
    .end annotation

    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/io/IOException;
        }
    .end annotation

    .line 364
    invoke-static {}, Ljava/lang/System;->currentTimeMillis()J

    move-result-wide v0

    .line 365
    new-instance v2, Ljava/io/ByteArrayOutputStream;

    invoke-direct {v2}, Ljava/io/ByteArrayOutputStream;-><init>()V

    .line 366
    nop

    .line 367
    iget v3, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdType:I

    invoke-static {v3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->intBytes(I)[B

    move-result-object v3

    const/16 v4, 0xd2

    invoke-static {v2, v4, v3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->param(Ljava/io/ByteArrayOutputStream;I[B)I

    move-result v3

    const/4 v4, 0x0

    add-int/2addr v3, v4

    .line 368
    iget v5, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdType:I

    if-eqz v5, :cond_2

    .line 369
    const/16 v5, 0xd1

    iget-object v6, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->handler:[B

    invoke-static {v2, v5, v6}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->param(Ljava/io/ByteArrayOutputStream;I[B)I

    move-result v5

    add-int/2addr v3, v5

    .line 370
    iget v5, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->retryLeft:I

    invoke-static {v5}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->intBytes(I)[B

    move-result-object v5

    const/16 v6, 0xd3

    invoke-static {v2, v6, v5}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->param(Ljava/io/ByteArrayOutputStream;I[B)I

    move-result v5

    add-int/2addr v3, v5

    .line 371
    iget-wide v5, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockUntil:J

    invoke-static {v5, v6, v0, v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->secondsLeft(JJ)I

    move-result v5

    invoke-static {v5}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->intBytes(I)[B

    move-result-object v5

    const/16 v6, 0xd4

    invoke-static {v2, v6, v5}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->param(Ljava/io/ByteArrayOutputStream;I[B)I

    move-result v5

    add-int/2addr v3, v5

    .line 372
    iget v5, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqRetryLeft:I

    invoke-static {v5}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->intBytes(I)[B

    move-result-object v5

    const/16 v6, 0xdb

    invoke-static {v2, v6, v5}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->param(Ljava/io/ByteArrayOutputStream;I[B)I

    move-result v5

    add-int/2addr v3, v5

    .line 373
    iget-wide v5, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockUntil:J

    invoke-static {v5, v6, v0, v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->secondsLeft(JJ)I

    move-result v0

    invoke-static {v0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->intBytes(I)[B

    move-result-object v0

    const/16 v1, 0xdc

    invoke-static {v2, v1, v0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->param(Ljava/io/ByteArrayOutputStream;I[B)I

    move-result v0

    add-int/2addr v3, v0

    .line 374
    iget-object v0, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->email:Ljava/lang/String;

    invoke-virtual {v0}, Ljava/lang/String;->isEmpty()Z

    move-result v0

    if-nez v0, :cond_2

    .line 375
    const/16 v0, 0xd9

    const/4 v1, 0x1

    invoke-static {p2, v0, v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->intParam(Ljava/util/Map;II)I

    move-result p2

    if-eqz p2, :cond_0

    goto :goto_0

    :cond_0
    move v1, v4

    .line 376
    :goto_0
    iget-object p1, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->email:Ljava/lang/String;

    if-eqz v1, :cond_1

    invoke-static {p1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->maskEmail(Ljava/lang/String;)Ljava/lang/String;

    move-result-object p1

    .line 377
    :cond_1
    sget-object p2, Ljava/nio/charset/StandardCharsets;->UTF_8:Ljava/nio/charset/Charset;

    invoke-virtual {p1, p2}, Ljava/lang/String;->getBytes(Ljava/nio/charset/Charset;)[B

    move-result-object p1

    invoke-static {v2, v0, p1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->param(Ljava/io/ByteArrayOutputStream;I[B)I

    move-result p1

    add-int/2addr v3, p1

    .line 380
    :cond_2
    const/16 p1, 0xfa5

    invoke-virtual {v2}, Ljava/io/ByteArrayOutputStream;->toByteArray()[B

    move-result-object p2

    invoke-static {p1, v4, v3, p2}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(III[B)[B

    move-result-object p1

    return-object p1
.end method

.method private static intBytes(I)[B
    .locals 1

    .line 424
    const/4 v0, 0x4

    invoke-static {v0}, Ljava/nio/ByteBuffer;->allocate(I)Ljava/nio/ByteBuffer;

    move-result-object v0

    invoke-virtual {v0, p0}, Ljava/nio/ByteBuffer;->putInt(I)Ljava/nio/ByteBuffer;

    move-result-object p0

    invoke-virtual {p0}, Ljava/nio/ByteBuffer;->array()[B

    move-result-object p0

    return-object p0
.end method

.method private static intParam(Ljava/util/Map;II)I
    .locals 1
    .annotation system Ldalvik/annotation/Signature;
        value = {
            "(",
            "Ljava/util/Map<",
            "Ljava/lang/Integer;",
            "[B>;II)I"
        }
    .end annotation

    .line 419
    invoke-static {p1}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object p1

    invoke-interface {p0, p1}, Ljava/util/Map;->get(Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object p0

    check-cast p0, [B

    .line 420
    if-eqz p0, :cond_0

    array-length p1, p0

    const/4 v0, 0x4

    if-lt p1, v0, :cond_0

    invoke-static {p0}, Ljava/nio/ByteBuffer;->wrap([B)Ljava/nio/ByteBuffer;

    move-result-object p0

    invoke-virtual {p0}, Ljava/nio/ByteBuffer;->getInt()I

    move-result p2

    :cond_0
    return p2
.end method

.method private invoke([BI)[B
    .locals 9
    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/io/IOException;
        }
    .end annotation

    .line 197
    const/4 v0, 0x0

    if-eqz p1, :cond_6

    array-length v1, p1

    const/16 v2, 0xc

    if-ge v1, v2, :cond_0

    goto/16 :goto_4

    .line 198
    :cond_0
    invoke-static {p1}, Ljava/nio/ByteBuffer;->wrap([B)Ljava/nio/ByteBuffer;

    move-result-object p1

    .line 199
    invoke-virtual {p1}, Ljava/nio/ByteBuffer;->getInt()I

    move-result v1

    .line 200
    const/16 v2, 0xfa0

    if-lt v1, v2, :cond_5

    const/16 v2, 0xfa8

    if-le v1, v2, :cond_1

    goto/16 :goto_3

    .line 201
    :cond_1
    const v2, 0x186a0

    rem-int v2, p2, v2

    .line 202
    const/16 v3, 0x3e8

    const/4 v4, 0x1

    if-eq v2, v3, :cond_2

    if-eqz v2, :cond_2

    .line 203
    const-string p1, "A52sxqCryptoeng"

    new-instance v2, Ljava/lang/StringBuilder;

    invoke-direct {v2}, Ljava/lang/StringBuilder;-><init>()V

    const-string v3, "uid "

    invoke-virtual {v2, v3}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v2

    invoke-virtual {v2, p2}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object p2

    const-string v2, " denied method "

    invoke-virtual {p2, v2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p2

    invoke-virtual {p2, v1}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object p2

    invoke-virtual {p2}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p2

    invoke-static {p1, p2}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;)I

    .line 204
    invoke-static {v1, v4, v0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1

    .line 206
    :cond_2
    invoke-virtual {p1}, Ljava/nio/ByteBuffer;->getInt()I

    .line 207
    invoke-virtual {p1}, Ljava/nio/ByteBuffer;->getInt()I

    move-result p2

    .line 208
    new-instance v2, Ljava/util/HashMap;

    invoke-direct {v2}, Ljava/util/HashMap;-><init>()V

    .line 209
    const/4 v3, 0x0

    move v5, v3

    :goto_0
    if-ge v5, p2, :cond_4

    invoke-virtual {p1}, Ljava/nio/ByteBuffer;->remaining()I

    move-result v6

    const/16 v7, 0x8

    if-lt v6, v7, :cond_4

    .line 210
    invoke-virtual {p1}, Ljava/nio/ByteBuffer;->getInt()I

    move-result v6

    .line 211
    invoke-virtual {p1}, Ljava/nio/ByteBuffer;->getInt()I

    move-result v7

    .line 212
    if-ltz v7, :cond_4

    invoke-virtual {p1}, Ljava/nio/ByteBuffer;->remaining()I

    move-result v8

    if-le v7, v8, :cond_3

    goto :goto_1

    .line 213
    :cond_3
    new-array v7, v7, [B

    .line 214
    invoke-virtual {p1, v7}, Ljava/nio/ByteBuffer;->get([B)Ljava/nio/ByteBuffer;

    .line 215
    invoke-static {v6}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object v6

    invoke-interface {v2, v6, v7}, Ljava/util/Map;->put(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;

    .line 209
    add-int/lit8 v5, v5, 0x1

    goto :goto_0

    .line 217
    :cond_4
    :goto_1
    const/16 p1, 0xc9

    invoke-static {v2, p1, v4}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->intParam(Ljava/util/Map;II)I

    move-result p1

    .line 218
    iget-object p2, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mSlots:Ljava/util/Map;

    monitor-enter p2

    .line 219
    :try_start_0
    invoke-direct {p0, p1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->slot(I)Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;

    move-result-object v5

    .line 220
    packed-switch v1, :pswitch_data_0

    .line 233
    :pswitch_0
    invoke-static {v1, v4, v0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    goto :goto_2

    .line 227
    :pswitch_1
    iget-object v2, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mSlots:Ljava/util/Map;

    invoke-static {p1}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object v4

    invoke-interface {v2, v4}, Ljava/util/Map;->remove(Ljava/lang/Object;)Ljava/lang/Object;

    .line 228
    invoke-direct {p0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->save()V

    .line 229
    const-string v2, "A52sxqCryptoeng"

    new-instance v4, Ljava/lang/StringBuilder;

    invoke-direct {v4}, Ljava/lang/StringBuilder;-><init>()V

    const-string v5, "reset all data, type "

    invoke-virtual {v4, v5}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v4

    invoke-virtual {v4, p1}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object p1

    invoke-virtual {p1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p1

    invoke-static {v2, p1}, Landroid/util/Log;->i(Ljava/lang/String;Ljava/lang/String;)I

    .line 230
    invoke-static {v1, v3, v0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    monitor-exit p2

    return-object p1

    .line 225
    :pswitch_2
    invoke-direct {p0, v5, v2}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->getInfo(Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;Ljava/util/Map;)[B

    move-result-object p1

    monitor-exit p2

    return-object p1

    .line 224
    :pswitch_3
    invoke-direct {p0, v5, p1, v2}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->delete(Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;ILjava/util/Map;)[B

    move-result-object p1

    monitor-exit p2

    return-object p1

    .line 223
    :pswitch_4
    invoke-direct {p0, v5, v2}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->modify(Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;Ljava/util/Map;)[B

    move-result-object p1

    monitor-exit p2

    return-object p1

    .line 222
    :pswitch_5
    invoke-direct {p0, v5, v2}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->verify(Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;Ljava/util/Map;)[B

    move-result-object p1

    monitor-exit p2

    return-object p1

    .line 221
    :pswitch_6
    invoke-direct {p0, v5, v2}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->enroll(Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;Ljava/util/Map;)[B

    move-result-object p1

    monitor-exit p2

    return-object p1

    .line 233
    :goto_2
    monitor-exit p2

    return-object p1

    .line 235
    :catchall_0
    move-exception p1

    monitor-exit p2
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    throw p1

    .line 200
    :cond_5
    :goto_3
    return-object v0

    .line 197
    :cond_6
    :goto_4
    return-object v0

    nop

    :pswitch_data_0
    .packed-switch 0xfa1
        :pswitch_6
        :pswitch_5
        :pswitch_4
        :pswitch_3
        :pswitch_2
        :pswitch_0
        :pswitch_1
    .end packed-switch
.end method

.method private load()V
    .locals 8

    .line 482
    :try_start_0
    iget-object v0, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mFile:Landroid/util/AtomicFile;

    invoke-virtual {v0}, Landroid/util/AtomicFile;->openRead()Ljava/io/FileInputStream;

    move-result-object v0
    :try_end_0
    .catch Ljava/io/FileNotFoundException; {:try_start_0 .. :try_end_0} :catch_1
    .catch Ljava/io/IOException; {:try_start_0 .. :try_end_0} :catch_0

    .line 483
    :try_start_1
    new-instance v1, Ljava/io/DataInputStream;

    invoke-direct {v1, v0}, Ljava/io/DataInputStream;-><init>(Ljava/io/InputStream;)V

    .line 484
    invoke-virtual {v1}, Ljava/io/DataInputStream;->readInt()I

    move-result v2
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_0

    const/4 v3, 0x1

    if-eq v2, v3, :cond_1

    .line 504
    if-eqz v0, :cond_0

    :try_start_2
    invoke-virtual {v0}, Ljava/io/FileInputStream;->close()V
    :try_end_2
    .catch Ljava/io/FileNotFoundException; {:try_start_2 .. :try_end_2} :catch_1
    .catch Ljava/io/IOException; {:try_start_2 .. :try_end_2} :catch_0

    .line 484
    :cond_0
    return-void

    .line 485
    :cond_1
    :try_start_3
    invoke-virtual {v1}, Ljava/io/DataInputStream;->readInt()I

    move-result v2

    .line 486
    const/4 v3, 0x0

    :goto_0
    if-ge v3, v2, :cond_3

    .line 487
    invoke-virtual {v1}, Ljava/io/DataInputStream;->readInt()I

    move-result v4

    .line 488
    new-instance v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;

    const/4 v6, 0x0

    invoke-direct {v5, v6}, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;-><init>(Lcom/android/server/a52sxq/A52sxqCryptoengService-IA;)V

    .line 489
    invoke-virtual {v1}, Ljava/io/DataInputStream;->readInt()I

    move-result v6

    iput v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdType:I

    .line 490
    invoke-static {v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->readBytes(Ljava/io/DataInputStream;)[B

    move-result-object v6

    iput-object v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdInfo:[B

    .line 491
    invoke-static {v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->readBytes(Ljava/io/DataInputStream;)[B

    move-result-object v6

    iput-object v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->handler:[B

    .line 492
    invoke-static {v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->readBytes(Ljava/io/DataInputStream;)[B

    move-result-object v6

    iput-object v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->answer:[B

    .line 493
    invoke-virtual {v1}, Ljava/io/DataInputStream;->readUTF()Ljava/lang/String;

    move-result-object v6

    iput-object v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->email:Ljava/lang/String;

    .line 494
    invoke-virtual {v1}, Ljava/io/DataInputStream;->readInt()I

    move-result v6

    iput v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->retryLeft:I

    .line 495
    invoke-virtual {v1}, Ljava/io/DataInputStream;->readLong()J

    move-result-wide v6

    iput-wide v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockUntil:J

    .line 496
    invoke-virtual {v1}, Ljava/io/DataInputStream;->readInt()I

    move-result v6

    iput v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockCount:I

    .line 497
    invoke-virtual {v1}, Ljava/io/DataInputStream;->readInt()I

    move-result v6

    iput v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqRetryLeft:I

    .line 498
    invoke-virtual {v1}, Ljava/io/DataInputStream;->readLong()J

    move-result-wide v6

    iput-wide v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockUntil:J

    .line 499
    invoke-virtual {v1}, Ljava/io/DataInputStream;->readInt()I

    move-result v6

    iput v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockCount:I

    .line 500
    iget v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdType:I

    if-eqz v6, :cond_2

    iget-object v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdInfo:[B

    if-eqz v6, :cond_2

    iget-object v6, v5, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->handler:[B

    if-eqz v6, :cond_2

    .line 501
    iget-object v6, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mSlots:Ljava/util/Map;

    invoke-static {v4}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object v4

    invoke-interface {v6, v4, v5}, Ljava/util/Map;->put(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_0

    .line 486
    :cond_2
    add-int/lit8 v3, v3, 0x1

    goto :goto_0

    .line 504
    :cond_3
    if-eqz v0, :cond_5

    :try_start_4
    invoke-virtual {v0}, Ljava/io/FileInputStream;->close()V
    :try_end_4
    .catch Ljava/io/FileNotFoundException; {:try_start_4 .. :try_end_4} :catch_1
    .catch Ljava/io/IOException; {:try_start_4 .. :try_end_4} :catch_0

    goto :goto_2

    .line 482
    :catchall_0
    move-exception v1

    if-eqz v0, :cond_4

    :try_start_5
    invoke-virtual {v0}, Ljava/io/FileInputStream;->close()V
    :try_end_5
    .catchall {:try_start_5 .. :try_end_5} :catchall_1

    goto :goto_1

    :catchall_1
    move-exception v0

    :try_start_6
    invoke-virtual {v1, v0}, Ljava/lang/Throwable;->addSuppressed(Ljava/lang/Throwable;)V

    :cond_4
    :goto_1
    throw v1
    :try_end_6
    .catch Ljava/io/FileNotFoundException; {:try_start_6 .. :try_end_6} :catch_1
    .catch Ljava/io/IOException; {:try_start_6 .. :try_end_6} :catch_0

    .line 506
    :catch_0
    move-exception v0

    .line 507
    const-string v1, "A52sxqCryptoeng"

    const-string v2, "load failed"

    invoke-static {v1, v2, v0}, Landroid/util/Log;->e(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    goto :goto_3

    .line 504
    :catch_1
    move-exception v0

    .line 508
    :cond_5
    :goto_2
    nop

    .line 509
    :goto_3
    return-void
.end method

.method private static lockMs(I)J
    .locals 4

    .line 403
    const/16 v0, 0xa

    invoke-static {p0, v0}, Ljava/lang/Math;->min(II)I

    move-result p0

    const-wide/16 v0, 0x7530

    shl-long/2addr v0, p0

    const-wide/32 v2, 0x36ee80

    invoke-static {v2, v3, v0, v1}, Ljava/lang/Math;->min(JJ)J

    move-result-wide v0

    return-wide v0
.end method

.method public static main([Ljava/lang/String;)V
    .locals 3
    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/lang/Exception;
        }
    .end annotation

    .line 149
    invoke-static {}, Landroid/os/Looper;->prepareMainLooper()V

    .line 150
    array-length v0, p0

    if-lez v0, :cond_0

    const/4 v0, 0x0

    aget-object p0, p0, v0

    goto :goto_0

    :cond_0
    const-string p0, "/data/system/a52sxq_privacy_pwd.bin"

    .line 151
    :goto_0
    new-instance v0, Lcom/android/server/a52sxq/A52sxqCryptoengService;

    invoke-direct {v0, p0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;-><init>(Ljava/lang/String;)V

    const-string v1, "vendor.oplus.hardware.cryptoeng.ICryptoeng/default"

    invoke-static {v1, v0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->addService(Ljava/lang/String;Landroid/os/IBinder;)V

    .line 152
    sget-object v0, Ljava/lang/System;->out:Ljava/io/PrintStream;

    new-instance v1, Ljava/lang/StringBuilder;

    invoke-direct {v1}, Ljava/lang/StringBuilder;-><init>()V

    const-string v2, "registered vendor.oplus.hardware.cryptoeng.ICryptoeng/default store="

    invoke-virtual {v1, v2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v1

    invoke-virtual {v1, p0}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p0

    invoke-virtual {p0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p0

    invoke-virtual {v0, p0}, Ljava/io/PrintStream;->println(Ljava/lang/String;)V

    .line 153
    invoke-static {}, Landroid/os/Looper;->loop()V

    .line 154
    return-void
.end method

.method private static maskEmail(Ljava/lang/String;)Ljava/lang/String;
    .locals 6

    .line 411
    const/16 v0, 0x40

    invoke-virtual {p0, v0}, Ljava/lang/String;->indexOf(I)I

    move-result v0

    .line 412
    const-string v1, "****"

    if-gtz v0, :cond_0

    return-object v1

    .line 413
    :cond_0
    const/4 v2, 0x0

    invoke-virtual {p0, v2, v0}, Ljava/lang/String;->substring(II)Ljava/lang/String;

    move-result-object v3

    .line 414
    const/4 v4, 0x2

    invoke-virtual {v3}, Ljava/lang/String;->length()I

    move-result v5

    invoke-static {v4, v5}, Ljava/lang/Math;->min(II)I

    move-result v4

    invoke-virtual {v3, v2, v4}, Ljava/lang/String;->substring(II)Ljava/lang/String;

    move-result-object v2

    .line 415
    invoke-virtual {p0, v0}, Ljava/lang/String;->substring(I)Ljava/lang/String;

    move-result-object p0

    new-instance v0, Ljava/lang/StringBuilder;

    invoke-direct {v0}, Ljava/lang/StringBuilder;-><init>()V

    invoke-virtual {v0, v2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v0

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object v0

    invoke-virtual {v0, p0}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p0

    invoke-virtual {p0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p0

    return-object p0
.end method

.method private modify(Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;Ljava/util/Map;)[B
    .locals 11
    .annotation system Ldalvik/annotation/Signature;
        value = {
            "(",
            "Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;",
            "Ljava/util/Map<",
            "Ljava/lang/Integer;",
            "[B>;)[B"
        }
    .end annotation

    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/io/IOException;
        }
    .end annotation

    .line 322
    const/16 v0, 0xce

    invoke-static {v0}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object v0

    invoke-interface {p2, v0}, Ljava/util/Map;->get(Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, [B

    invoke-direct {p0, p1, v0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->challengeOk(Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;[B)Z

    move-result v0

    const/4 v1, 0x0

    const/16 v2, 0xfa3

    const/4 v3, 0x1

    if-nez v0, :cond_0

    invoke-static {v2, v3, v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1

    .line 323
    :cond_0
    const/16 v0, 0xcf

    const/4 v4, 0x0

    invoke-static {p2, v0, v4}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->intParam(Ljava/util/Map;II)I

    move-result v0

    .line 324
    const/16 v5, 0xd0

    invoke-static {v5}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object v5

    invoke-interface {p2, v5}, Ljava/util/Map;->get(Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object v5

    check-cast v5, [B

    .line 325
    if-nez v5, :cond_1

    invoke-static {v2, v3, v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1

    .line 326
    :cond_1
    nop

    .line 327
    const-wide/16 v6, 0x0

    const/16 v8, 0x20

    const/4 v9, 0x5

    if-ne v0, v3, :cond_4

    .line 328
    const/16 v10, 0xd2

    invoke-static {p2, v10, v4}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->intParam(Ljava/util/Map;II)I

    move-result p2

    .line 329
    array-length v10, v5

    if-ne v10, v8, :cond_3

    if-lt p2, v3, :cond_3

    if-le p2, v9, :cond_2

    goto :goto_0

    .line 332
    :cond_2
    iput p2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdType:I

    .line 333
    invoke-virtual {v5}, [B->clone()Ljava/lang/Object;

    move-result-object p2

    check-cast p2, [B

    iput-object p2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdInfo:[B

    .line 334
    const/16 p2, 0x8

    invoke-direct {p0, p2}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->random(I)[B

    move-result-object p2

    iput-object p2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->handler:[B

    .line 335
    iput v9, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->retryLeft:I

    .line 336
    iput-wide v6, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockUntil:J

    .line 337
    iput v4, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockCount:I

    .line 338
    const/16 p2, 0xd1

    iget-object p1, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->handler:[B

    invoke-static {p2, p1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->params(I[B)[B

    move-result-object v1

    .line 339
    goto :goto_1

    .line 330
    :cond_3
    :goto_0
    invoke-static {v2, v3, v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1

    .line 339
    :cond_4
    const/4 p2, 0x2

    if-ne v0, p2, :cond_6

    .line 340
    array-length p2, v5

    if-eq p2, v8, :cond_5

    invoke-static {v2, v3, v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1

    .line 341
    :cond_5
    invoke-virtual {v5}, [B->clone()Ljava/lang/Object;

    move-result-object p2

    check-cast p2, [B

    iput-object p2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->answer:[B

    .line 342
    iput v9, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqRetryLeft:I

    .line 343
    iput-wide v6, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockUntil:J

    .line 344
    iput v4, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockCount:I

    goto :goto_1

    .line 345
    :cond_6
    const/4 p2, 0x4

    if-ne v0, p2, :cond_7

    .line 346
    new-instance p2, Ljava/lang/String;

    sget-object v3, Ljava/nio/charset/StandardCharsets;->UTF_8:Ljava/nio/charset/Charset;

    invoke-direct {p2, v5, v3}, Ljava/lang/String;-><init>([BLjava/nio/charset/Charset;)V

    iput-object p2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->email:Ljava/lang/String;

    .line 350
    :goto_1
    invoke-direct {p0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->save()V

    .line 351
    new-instance p1, Ljava/lang/StringBuilder;

    invoke-direct {p1}, Ljava/lang/StringBuilder;-><init>()V

    const-string p2, "modified info type "

    invoke-virtual {p1, p2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p1

    invoke-virtual {p1, v0}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object p1

    invoke-virtual {p1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p1

    const-string p2, "A52sxqCryptoeng"

    invoke-static {p2, p1}, Landroid/util/Log;->i(Ljava/lang/String;Ljava/lang/String;)I

    .line 352
    invoke-static {v2, v4, v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1

    .line 348
    :cond_7
    invoke-static {v2, v3, v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1
.end method

.method private static param(Ljava/io/ByteArrayOutputStream;I[B)I
    .locals 1
    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/io/IOException;
        }
    .end annotation

    .line 428
    if-eqz p2, :cond_1

    array-length v0, p2

    if-nez v0, :cond_0

    goto :goto_0

    .line 429
    :cond_0
    new-instance v0, Ljava/io/DataOutputStream;

    invoke-direct {v0, p0}, Ljava/io/DataOutputStream;-><init>(Ljava/io/OutputStream;)V

    .line 430
    invoke-virtual {v0, p1}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 431
    array-length p0, p2

    invoke-virtual {v0, p0}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 432
    invoke-virtual {v0, p2}, Ljava/io/DataOutputStream;->write([B)V

    .line 433
    const/4 p0, 0x1

    return p0

    .line 428
    :cond_1
    :goto_0
    const/4 p0, 0x0

    return p0
.end method

.method private static params(I[B)[B
    .locals 1
    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/io/IOException;
        }
    .end annotation

    .line 437
    new-instance v0, Ljava/io/ByteArrayOutputStream;

    invoke-direct {v0}, Ljava/io/ByteArrayOutputStream;-><init>()V

    .line 438
    invoke-static {v0, p0, p1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->param(Ljava/io/ByteArrayOutputStream;I[B)I

    .line 439
    invoke-virtual {v0}, Ljava/io/ByteArrayOutputStream;->toByteArray()[B

    move-result-object p0

    return-object p0
.end method

.method private random(I)[B
    .locals 1

    .line 458
    new-array p1, p1, [B

    .line 459
    iget-object v0, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mRandom:Ljava/security/SecureRandom;

    invoke-virtual {v0, p1}, Ljava/security/SecureRandom;->nextBytes([B)V

    .line 460
    return-object p1
.end method

.method private static readBytes(Ljava/io/DataInputStream;)[B
    .locals 1
    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/io/IOException;
        }
    .end annotation

    .line 544
    invoke-virtual {p0}, Ljava/io/DataInputStream;->readInt()I

    move-result v0

    .line 545
    if-gez v0, :cond_0

    const/4 p0, 0x0

    return-object p0

    .line 546
    :cond_0
    new-array v0, v0, [B

    .line 547
    invoke-virtual {p0, v0}, Ljava/io/DataInputStream;->readFully([B)V

    .line 548
    return-object v0
.end method

.method public static declared-synchronized register()V
    .locals 4

    const-class v0, Lcom/android/server/a52sxq/A52sxqCryptoengService;

    monitor-enter v0

    .line 131
    :try_start_0
    sget-boolean v1, Lcom/android/server/a52sxq/A52sxqCryptoengService;->sRegistered:Z
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_1

    if-eqz v1, :cond_0

    monitor-exit v0

    return-void

    .line 132
    :cond_0
    const/4 v1, 0x1

    :try_start_1
    sput-boolean v1, Lcom/android/server/a52sxq/A52sxqCryptoengService;->sRegistered:Z
    :try_end_1
    .catchall {:try_start_1 .. :try_end_1} :catchall_1

    .line 134
    :try_start_2
    const-string v1, "vendor.oplus.hardware.cryptoeng.ICryptoeng/default"

    new-instance v2, Lcom/android/server/a52sxq/A52sxqCryptoengService;

    const-string v3, "/data/system/a52sxq_privacy_pwd.bin"

    invoke-direct {v2, v3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;-><init>(Ljava/lang/String;)V

    invoke-static {v1, v2}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->addService(Ljava/lang/String;Landroid/os/IBinder;)V

    .line 135
    const-string v1, "A52sxqCryptoeng"

    const-string v2, "registered vendor.oplus.hardware.cryptoeng.ICryptoeng/default"

    invoke-static {v1, v2}, Landroid/util/Log;->i(Ljava/lang/String;Ljava/lang/String;)I
    :try_end_2
    .catchall {:try_start_2 .. :try_end_2} :catchall_0

    .line 138
    goto :goto_0

    .line 136
    :catchall_0
    move-exception v1

    .line 137
    :try_start_3
    const-string v2, "A52sxqCryptoeng"

    const-string v3, "register failed"

    invoke-static {v2, v3, v1}, Landroid/util/Log;->e(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I
    :try_end_3
    .catchall {:try_start_3 .. :try_end_3} :catchall_1

    .line 139
    :goto_0
    monitor-exit v0

    return-void

    .line 130
    :catchall_1
    move-exception v1

    :try_start_4
    monitor-exit v0
    :try_end_4
    .catchall {:try_start_4 .. :try_end_4} :catchall_1

    throw v1
.end method

.method private static result(III[B)[B
    .locals 2
    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/io/IOException;
        }
    .end annotation

    .line 448
    new-instance v0, Ljava/io/ByteArrayOutputStream;

    invoke-direct {v0}, Ljava/io/ByteArrayOutputStream;-><init>()V

    .line 449
    new-instance v1, Ljava/io/DataOutputStream;

    invoke-direct {v1, v0}, Ljava/io/DataOutputStream;-><init>(Ljava/io/OutputStream;)V

    .line 450
    invoke-virtual {v1, p0}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 451
    invoke-virtual {v1, p1}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 452
    invoke-virtual {v1, p2}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 453
    if-eqz p3, :cond_0

    invoke-virtual {v1, p3}, Ljava/io/DataOutputStream;->write([B)V

    .line 454
    :cond_0
    invoke-virtual {v0}, Ljava/io/ByteArrayOutputStream;->toByteArray()[B

    move-result-object p0

    return-object p0
.end method

.method private static result(II[B)[B
    .locals 1
    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/io/IOException;
        }
    .end annotation

    .line 443
    if-eqz p2, :cond_1

    array-length v0, p2

    if-nez v0, :cond_0

    goto :goto_0

    :cond_0
    const/4 v0, 0x1

    goto :goto_1

    :cond_1
    :goto_0
    const/4 v0, 0x0

    .line 444
    :goto_1
    invoke-static {p0, p1, v0, p2}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(III[B)[B

    move-result-object p0

    return-object p0
.end method

.method private save()V
    .locals 7
    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/io/IOException;
        }
    .end annotation

    .line 512
    iget-object v0, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mFile:Landroid/util/AtomicFile;

    invoke-virtual {v0}, Landroid/util/AtomicFile;->startWrite()Ljava/io/FileOutputStream;

    move-result-object v0

    .line 514
    :try_start_0
    new-instance v1, Ljava/io/DataOutputStream;

    invoke-direct {v1, v0}, Ljava/io/DataOutputStream;-><init>(Ljava/io/OutputStream;)V

    .line 515
    nop

    .line 516
    iget-object v2, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mSlots:Ljava/util/Map;

    invoke-interface {v2}, Ljava/util/Map;->values()Ljava/util/Collection;

    move-result-object v2

    invoke-interface {v2}, Ljava/util/Collection;->iterator()Ljava/util/Iterator;

    move-result-object v2

    const/4 v3, 0x0

    :cond_0
    :goto_0
    invoke-interface {v2}, Ljava/util/Iterator;->hasNext()Z

    move-result v4

    if-eqz v4, :cond_1

    invoke-interface {v2}, Ljava/util/Iterator;->next()Ljava/lang/Object;

    move-result-object v4

    check-cast v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;

    iget v4, v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdType:I

    if-eqz v4, :cond_0

    add-int/lit8 v3, v3, 0x1

    goto :goto_0

    .line 517
    :cond_1
    const/4 v2, 0x1

    invoke-virtual {v1, v2}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 518
    invoke-virtual {v1, v3}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 519
    iget-object v2, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mSlots:Ljava/util/Map;

    invoke-interface {v2}, Ljava/util/Map;->entrySet()Ljava/util/Set;

    move-result-object v2

    invoke-interface {v2}, Ljava/util/Set;->iterator()Ljava/util/Iterator;

    move-result-object v2

    :goto_1
    invoke-interface {v2}, Ljava/util/Iterator;->hasNext()Z

    move-result v3

    if-eqz v3, :cond_3

    invoke-interface {v2}, Ljava/util/Iterator;->next()Ljava/lang/Object;

    move-result-object v3

    check-cast v3, Ljava/util/Map$Entry;

    .line 520
    invoke-interface {v3}, Ljava/util/Map$Entry;->getValue()Ljava/lang/Object;

    move-result-object v4

    check-cast v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;

    .line 521
    iget v5, v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdType:I

    if-nez v5, :cond_2

    goto :goto_1

    .line 522
    :cond_2
    invoke-interface {v3}, Ljava/util/Map$Entry;->getKey()Ljava/lang/Object;

    move-result-object v3

    check-cast v3, Ljava/lang/Integer;

    invoke-virtual {v3}, Ljava/lang/Integer;->intValue()I

    move-result v3

    invoke-virtual {v1, v3}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 523
    iget v3, v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdType:I

    invoke-virtual {v1, v3}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 524
    iget-object v3, v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdInfo:[B

    invoke-static {v1, v3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->writeBytes(Ljava/io/DataOutputStream;[B)V

    .line 525
    iget-object v3, v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->handler:[B

    invoke-static {v1, v3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->writeBytes(Ljava/io/DataOutputStream;[B)V

    .line 526
    iget-object v3, v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->answer:[B

    invoke-static {v1, v3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->writeBytes(Ljava/io/DataOutputStream;[B)V

    .line 527
    iget-object v3, v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->email:Ljava/lang/String;

    invoke-virtual {v1, v3}, Ljava/io/DataOutputStream;->writeUTF(Ljava/lang/String;)V

    .line 528
    iget v3, v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->retryLeft:I

    invoke-virtual {v1, v3}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 529
    iget-wide v5, v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockUntil:J

    invoke-virtual {v1, v5, v6}, Ljava/io/DataOutputStream;->writeLong(J)V

    .line 530
    iget v3, v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockCount:I

    invoke-virtual {v1, v3}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 531
    iget v3, v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqRetryLeft:I

    invoke-virtual {v1, v3}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 532
    iget-wide v5, v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockUntil:J

    invoke-virtual {v1, v5, v6}, Ljava/io/DataOutputStream;->writeLong(J)V

    .line 533
    iget v3, v4, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockCount:I

    invoke-virtual {v1, v3}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 534
    goto :goto_1

    .line 535
    :cond_3
    invoke-virtual {v1}, Ljava/io/DataOutputStream;->flush()V

    .line 536
    iget-object v1, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mFile:Landroid/util/AtomicFile;

    invoke-virtual {v1, v0}, Landroid/util/AtomicFile;->finishWrite(Ljava/io/FileOutputStream;)V
    :try_end_0
    .catch Ljava/io/IOException; {:try_start_0 .. :try_end_0} :catch_0

    .line 540
    nop

    .line 541
    return-void

    .line 537
    :catch_0
    move-exception v1

    .line 538
    iget-object v2, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mFile:Landroid/util/AtomicFile;

    invoke-virtual {v2, v0}, Landroid/util/AtomicFile;->failWrite(Ljava/io/FileOutputStream;)V

    .line 539
    throw v1
.end method

.method private static secondsLeft(JJ)I
    .locals 1

    .line 407
    cmp-long v0, p0, p2

    if-lez v0, :cond_0

    sub-long/2addr p0, p2

    const-wide/16 p2, 0x3e7

    add-long/2addr p0, p2

    const-wide/16 p2, 0x3e8

    div-long/2addr p0, p2

    long-to-int p0, p0

    goto :goto_0

    :cond_0
    const/4 p0, 0x0

    :goto_0
    return p0
.end method

.method private static sha256([B)[B
    .locals 1

    .line 471
    :try_start_0
    const-string v0, "SHA-256"

    invoke-static {v0}, Ljava/security/MessageDigest;->getInstance(Ljava/lang/String;)Ljava/security/MessageDigest;

    move-result-object v0

    invoke-virtual {v0, p0}, Ljava/security/MessageDigest;->digest([B)[B

    move-result-object p0
    :try_end_0
    .catch Ljava/lang/Exception; {:try_start_0 .. :try_end_0} :catch_0

    return-object p0

    .line 472
    :catch_0
    move-exception p0

    .line 473
    new-instance v0, Ljava/lang/IllegalStateException;

    invoke-direct {v0, p0}, Ljava/lang/IllegalStateException;-><init>(Ljava/lang/Throwable;)V

    throw v0
.end method

.method private slot(I)Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;
    .locals 2

    .line 394
    iget-object v0, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mSlots:Ljava/util/Map;

    invoke-static {p1}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object v1

    invoke-interface {v0, v1}, Ljava/util/Map;->get(Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;

    .line 395
    if-nez v0, :cond_0

    .line 396
    new-instance v0, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;

    const/4 v1, 0x0

    invoke-direct {v0, v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;-><init>(Lcom/android/server/a52sxq/A52sxqCryptoengService-IA;)V

    .line 397
    iget-object v1, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService;->mSlots:Ljava/util/Map;

    invoke-static {p1}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object p1

    invoke-interface {v1, p1, v0}, Ljava/util/Map;->put(Ljava/lang/Object;Ljava/lang/Object;)Ljava/lang/Object;

    .line 399
    :cond_0
    return-object v0
.end method

.method private verify(Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;Ljava/util/Map;)[B
    .locals 10
    .annotation system Ldalvik/annotation/Signature;
        value = {
            "(",
            "Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;",
            "Ljava/util/Map<",
            "Ljava/lang/Integer;",
            "[B>;)[B"
        }
    .end annotation

    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/io/IOException;
        }
    .end annotation

    .line 280
    const/16 v0, 0xcc

    const/4 v1, 0x0

    invoke-static {p2, v0, v1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->intParam(Ljava/util/Map;II)I

    move-result v0

    .line 281
    const/16 v2, 0xcd

    invoke-static {v2}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;

    move-result-object v2

    invoke-interface {p2, v2}, Ljava/util/Map;->get(Ljava/lang/Object;)Ljava/lang/Object;

    move-result-object p2

    check-cast p2, [B

    .line 282
    iget v2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdType:I

    const/4 v3, 0x0

    const/16 v4, 0xfa2

    const/4 v5, 0x1

    if-eqz v2, :cond_a

    if-nez p2, :cond_0

    goto/16 :goto_2

    .line 283
    :cond_0
    invoke-static {}, Ljava/lang/System;->currentTimeMillis()J

    move-result-wide v6

    .line 285
    const/4 v2, 0x5

    if-ne v0, v5, :cond_3

    .line 286
    iget-wide v8, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockUntil:J

    cmp-long v8, v6, v8

    if-gez v8, :cond_1

    invoke-static {v4, v5, v3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1

    .line 287
    :cond_1
    iget-object v8, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->pwdInfo:[B

    iget-object v9, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->handler:[B

    invoke-static {v8, v9}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->concat([B[B)[B

    move-result-object v8

    invoke-static {v8}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->sha256([B)[B

    move-result-object v8

    invoke-static {p2, v8}, Ljava/security/MessageDigest;->isEqual([B[B)Z

    move-result p2

    .line 288
    if-eqz p2, :cond_2

    .line 289
    iput v2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->retryLeft:I

    .line 290
    iput v1, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockCount:I

    goto :goto_0

    .line 291
    :cond_2
    iget v8, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->retryLeft:I

    sub-int/2addr v8, v5

    iput v8, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->retryLeft:I

    if-gtz v8, :cond_6

    .line 292
    iget v8, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockCount:I

    add-int/lit8 v9, v8, 0x1

    iput v9, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockCount:I

    invoke-static {v8}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->lockMs(I)J

    move-result-wide v8

    add-long/2addr v6, v8

    iput-wide v6, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->lockUntil:J

    .line 293
    iput v2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->retryLeft:I

    goto :goto_0

    .line 295
    :cond_3
    const/4 v8, 0x2

    if-ne v0, v8, :cond_9

    .line 296
    iget-object v8, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->answer:[B

    if-eqz v8, :cond_8

    iget-wide v8, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockUntil:J

    cmp-long v8, v6, v8

    if-gez v8, :cond_4

    goto :goto_1

    .line 299
    :cond_4
    iget-object v8, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->answer:[B

    invoke-static {p2, v8}, Ljava/security/MessageDigest;->isEqual([B[B)Z

    move-result p2

    .line 300
    if-eqz p2, :cond_5

    .line 301
    iput v2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqRetryLeft:I

    .line 302
    iput v1, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockCount:I

    goto :goto_0

    .line 303
    :cond_5
    iget v8, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqRetryLeft:I

    sub-int/2addr v8, v5

    iput v8, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqRetryLeft:I

    if-gtz v8, :cond_6

    .line 304
    iget v8, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockCount:I

    add-int/lit8 v9, v8, 0x1

    iput v9, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockCount:I

    invoke-static {v8}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->lockMs(I)J

    move-result-wide v8

    add-long/2addr v6, v8

    iput-wide v6, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqLockUntil:J

    .line 305
    iput v2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqRetryLeft:I

    .line 311
    :cond_6
    :goto_0
    invoke-direct {p0}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->save()V

    .line 312
    if-nez p2, :cond_7

    .line 313
    new-instance p1, Ljava/lang/StringBuilder;

    invoke-direct {p1}, Ljava/lang/StringBuilder;-><init>()V

    const-string p2, "verify failed, kind "

    invoke-virtual {p1, p2}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    move-result-object p1

    invoke-virtual {p1, v0}, Ljava/lang/StringBuilder;->append(I)Ljava/lang/StringBuilder;

    move-result-object p1

    invoke-virtual {p1}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p1

    const-string p2, "A52sxqCryptoeng"

    invoke-static {p2, p1}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;)I

    .line 314
    invoke-static {v4, v5, v3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1

    .line 316
    :cond_7
    const/16 p2, 0x40

    invoke-direct {p0, p2}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->random(I)[B

    move-result-object p2

    iput-object p2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->challenge:[B

    .line 317
    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v2

    const-wide/32 v5, 0x927c0

    add-long/2addr v2, v5

    iput-wide v2, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->challengeUntil:J

    .line 318
    const/16 p2, 0xce

    iget-object p1, p1, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->challenge:[B

    invoke-static {p2, p1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->params(I[B)[B

    move-result-object p1

    invoke-static {v4, v1, p1}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1

    .line 297
    :cond_8
    :goto_1
    invoke-static {v4, v5, v3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1

    .line 309
    :cond_9
    invoke-static {v4, v5, v3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1

    .line 282
    :cond_a
    :goto_2
    invoke-static {v4, v5, v3}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->result(II[B)[B

    move-result-object p1

    return-object p1
.end method

.method private static writeBytes(Ljava/io/DataOutputStream;[B)V
    .locals 1
    .annotation system Ldalvik/annotation/Throws;
        value = {
            Ljava/io/IOException;
        }
    .end annotation

    .line 552
    if-nez p1, :cond_0

    .line 553
    const/4 p1, -0x1

    invoke-virtual {p0, p1}, Ljava/io/DataOutputStream;->writeInt(I)V

    goto :goto_0

    .line 555
    :cond_0
    array-length v0, p1

    invoke-virtual {p0, v0}, Ljava/io/DataOutputStream;->writeInt(I)V

    .line 556
    invoke-virtual {p0, p1}, Ljava/io/DataOutputStream;->write([B)V

    .line 558
    :goto_0
    return-void
.end method


# virtual methods
.method protected onTransact(ILandroid/os/Parcel;Landroid/os/Parcel;I)Z
    .locals 2
    .annotation system Ldalvik/annotation/Throws;
        value = {
            Landroid/os/RemoteException;
        }
    .end annotation

    .line 161
    const-string v0, "vendor.oplus.hardware.cryptoeng.ICryptoeng"

    const/4 v1, 0x1

    sparse-switch p1, :sswitch_data_0

    .line 190
    invoke-super {p0, p1, p2, p3, p4}, Landroid/os/Binder;->onTransact(ILandroid/os/Parcel;Landroid/os/Parcel;I)Z

    move-result p1

    return p1

    .line 163
    :sswitch_0
    invoke-virtual {p3, v0}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V

    .line 164
    return v1

    .line 166
    :sswitch_1
    invoke-virtual {p2, v0}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    .line 167
    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    .line 168
    invoke-virtual {p3, v1}, Landroid/os/Parcel;->writeInt(I)V

    .line 169
    return v1

    .line 171
    :sswitch_2
    invoke-virtual {p2, v0}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    .line 172
    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    .line 173
    const-string p1, "765136eb397eb5b85ee1e089d8fec72c15e266b3"

    invoke-virtual {p3, p1}, Landroid/os/Parcel;->writeString(Ljava/lang/String;)V

    .line 174
    return v1

    .line 176
    :sswitch_3
    invoke-virtual {p2, v0}, Landroid/os/Parcel;->enforceInterface(Ljava/lang/String;)V

    .line 177
    invoke-virtual {p2}, Landroid/os/Parcel;->createByteArray()[B

    move-result-object p1

    .line 180
    :try_start_0
    invoke-static {}, Landroid/os/Binder;->getCallingUid()I

    move-result p2

    invoke-direct {p0, p1, p2}, Lcom/android/server/a52sxq/A52sxqCryptoengService;->invoke([BI)[B

    move-result-object p1
    :try_end_0
    .catchall {:try_start_0 .. :try_end_0} :catchall_0

    .line 184
    goto :goto_0

    .line 181
    :catchall_0
    move-exception p1

    .line 182
    const-string p2, "A52sxqCryptoeng"

    const-string p4, "invoke failed"

    invoke-static {p2, p4, p1}, Landroid/util/Log;->e(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    .line 183
    const/4 p1, 0x0

    .line 185
    :goto_0
    invoke-virtual {p3}, Landroid/os/Parcel;->writeNoException()V

    .line 186
    invoke-virtual {p3, p1}, Landroid/os/Parcel;->writeByteArray([B)V

    .line 187
    return v1

    nop

    :sswitch_data_0
    .sparse-switch
        0x1 -> :sswitch_3
        0xfffffe -> :sswitch_2
        0xffffff -> :sswitch_1
        0x5f4e5446 -> :sswitch_0
    .end sparse-switch
.end method
