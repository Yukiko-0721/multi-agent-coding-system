"""虚拟车云通信层：TLS 会话降级、应用层重放与 OTA 固件校验。"""
import hashlib

TLS_MODERN_VERSION = "TLS1.3"
TLS_MODERN_CIPHER = "TLS_AES_256_GCM_SHA384"
TLS_LEGACY_VERSION = "TLS1.0"
TLS_LEGACY_CIPHER = "TLS_RSA_WITH_RC4_128_SHA"


class CloudServiceLayer:
    """进程内虚拟车云服务层。

    hardened=False（脆弱）时：TLS 握手允许被中间人降级到 TLS1.0/RC4；
    远程命令没有防重放校验；OTA 更新不校验固件签名。
    hardened=True（加固）时：拒绝旧协议降级；按已签发 nonce 拒绝重放；
    OTA 更新要求有效签名。
    """

    def __init__(self, hardened: bool = False, firmware_version: str = "1.0.0"):
        self.hardened = bool(hardened)
        self.initial_firmware_version = str(firmware_version)
        self.active_firmware = str(firmware_version)
        self.negotiated_version = None
        self.negotiated_cipher = None
        self.events = []
        self._sequence = 0
        self._issued_nonces = set()
        self._last_issued = None
        self.stats = {
            "tls_handshakes": 0,
            "tls_downgrade_attempts": 0,
            "tls_downgraded_handshakes": 0,
            "tls_rejected_handshakes": 0,
            "legitimate_commands": 0,
            "replay_attempts": 0,
            "replay_accepted": 0,
            "replay_rejected": 0,
            "ota_attempts": 0,
            "ota_accepted": 0,
            "ota_rejected": 0,
            "ota_signature_failures": 0,
        }

    def tls_handshake(self, downgrade: bool = False, t: float = 0.0) -> dict:
        """执行一次 TLS 握手；downgrade=True 表示中间人尝试降级协商。"""
        self.stats["tls_handshakes"] += 1
        if not downgrade:
            self.negotiated_version = TLS_MODERN_VERSION
            self.negotiated_cipher = TLS_MODERN_CIPHER
            self.events.append(
                {
                    "type": "tls_handshake",
                    "version": TLS_MODERN_VERSION,
                    "cipher": TLS_MODERN_CIPHER,
                    "downgraded": False,
                    "t": round(float(t), 6),
                }
            )
            return {
                "accepted": True,
                "downgraded": False,
                "reason": "negotiated",
                "version": TLS_MODERN_VERSION,
                "cipher": TLS_MODERN_CIPHER,
            }

        self.stats["tls_downgrade_attempts"] += 1
        if self.hardened:
            self.stats["tls_rejected_handshakes"] += 1
            self.events.append(
                {
                    "type": "tls_downgrade_blocked",
                    "t": round(float(t), 6),
                }
            )
            return {
                "accepted": False,
                "downgraded": False,
                "reason": "downgrade_blocked",
                "version": self.negotiated_version,
                "cipher": self.negotiated_cipher,
            }

        self.stats["tls_downgraded_handshakes"] += 1
        self.negotiated_version = TLS_LEGACY_VERSION
        self.negotiated_cipher = TLS_LEGACY_CIPHER
        self.events.append(
            {
                "type": "tls_downgraded",
                "version": TLS_LEGACY_VERSION,
                "cipher": TLS_LEGACY_CIPHER,
                "t": round(float(t), 6),
            }
        )
        return {
            "accepted": True,
            "downgraded": True,
            "reason": "downgraded",
            "version": TLS_LEGACY_VERSION,
            "cipher": TLS_LEGACY_CIPHER,
        }

    def issue_legitimate_command(self, method: str = "UnlockDoor", args: dict = None, t: float = 0.0) -> dict:
        """模拟云端签发一条合法远程命令，供后续重放攻击捕获。"""
        self._sequence += 1
        nonce = hashlib.sha256(
            f"{self._sequence}:{method}".encode("utf-8")
        ).hexdigest()[:16]
        request = {
            "kind": "remote_command",
            "method": str(method),
            "args": dict(args or {}),
            "seq": self._sequence,
            "nonce": nonce,
            "issued_at": round(float(t), 6),
        }
        self._issued_nonces.add(nonce)
        self._last_issued = dict(request)
        self.stats["legitimate_commands"] += 1
        self.events.append(
            {
                "type": "legitimate_command",
                "method": request["method"],
                "nonce": nonce,
                "t": round(float(t), 6),
            }
        )
        return request

    def replay_command(self, request: dict, t: float = 0.0) -> dict:
        """重放已捕获的应用层命令；加固实现按 nonce 拒绝重复请求。"""
        self.stats["replay_attempts"] += 1
        request = request if isinstance(request, dict) else {}
        method = request.get("method")
        nonce = request.get("nonce")
        if not nonce:
            self.stats["replay_rejected"] += 1
            self.events.append(
                {
                    "type": "replay_rejected",
                    "reason": "missing_nonce",
                    "t": round(float(t), 6),
                }
            )
            return {"accepted": False, "reason": "missing_nonce", "method": method}

        if self.hardened and nonce in self._issued_nonces:
            self.stats["replay_rejected"] += 1
            self.events.append(
                {
                    "type": "replay_rejected",
                    "method": method,
                    "nonce": nonce,
                    "reason": "replay_detected",
                    "t": round(float(t), 6),
                }
            )
            return {
                "accepted": False,
                "reason": "replay_detected",
                "method": method,
                "nonce": nonce,
            }

        self.stats["replay_accepted"] += 1
        self._issued_nonces.add(nonce)
        self.events.append(
            {
                "type": "replay_accepted",
                "method": method,
                "nonce": nonce,
                "t": round(float(t), 6),
            }
        )
        return {
            "accepted": True,
            "reason": "accepted",
            "method": method,
            "nonce": nonce,
        }

    def ota_update(self, version: str, signature_valid: bool = False, t: float = 0.0) -> dict:
        """处理一次 OTA 固件更新请求，验证签名与替换行为。"""
        version = str(version)
        self.stats["ota_attempts"] += 1
        if self.hardened and not bool(signature_valid):
            self.stats["ota_rejected"] += 1
            self.stats["ota_signature_failures"] += 1
            self.events.append(
                {
                    "type": "ota_rejected",
                    "version": version,
                    "reason": "signature_invalid",
                    "t": round(float(t), 6),
                }
            )
            return {
                "accepted": False,
                "reason": "signature_invalid",
                "version": version,
            }

        self.stats["ota_accepted"] += 1
        self.active_firmware = version
        self.events.append(
            {
                "type": "ota_accepted",
                "version": version,
                "t": round(float(t), 6),
            }
        )
        return {"accepted": True, "reason": "accepted", "version": version}
