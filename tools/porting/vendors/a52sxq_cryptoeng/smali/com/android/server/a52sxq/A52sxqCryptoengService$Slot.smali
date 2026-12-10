.class final Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;
.super Ljava/lang/Object;
.source "A52sxqCryptoengService.java"


# annotations
.annotation system Ldalvik/annotation/EnclosingClass;
    value = Lcom/android/server/a52sxq/A52sxqCryptoengService;
.end annotation

.annotation system Ldalvik/annotation/InnerClass;
    accessFlags = 0x1a
    name = "Slot"
.end annotation


# instance fields
.field answer:[B

.field challenge:[B

.field challengeUntil:J

.field email:Ljava/lang/String;

.field handler:[B

.field lockCount:I

.field lockUntil:J

.field pwdInfo:[B

.field pwdType:I

.field retryLeft:I

.field sqLockCount:I

.field sqLockUntil:J

.field sqRetryLeft:I


# direct methods
.method private constructor <init>()V
    .locals 1

    .line 100
    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    .line 105
    const-string v0, ""

    iput-object v0, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->email:Ljava/lang/String;

    .line 106
    const/4 v0, 0x5

    iput v0, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->retryLeft:I

    .line 109
    iput v0, p0, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;->sqRetryLeft:I

    return-void
.end method

.method synthetic constructor <init>(Lcom/android/server/a52sxq/A52sxqCryptoengService-IA;)V
    .locals 0

    invoke-direct {p0}, Lcom/android/server/a52sxq/A52sxqCryptoengService$Slot;-><init>()V

    return-void
.end method
