"""虚拟 SOME/IP 方法调用 + UDS SecurityAccess 服务层（脆弱 / 加固双实现）。"""
import secrets
from typing import List, Optional

SERVICE_PIN = "2468"
METHOD_NAMES = ("EmergencyStop", "SetSpeedLimit", "UnlockDoor")
VULNERABLE_SEED_XOR = 0x5A
VULNERABLE_SEED_MAX = 256


class SomeIpUdsServiceLayer:
    """进程内虚拟服务层。

    hardened=False（脆弱）：方法调用免认证；seed 为 8 位随机数且 key = seed XOR 0x5A；
    无限速；单 tick 请求数超过上限记为 dos_overload_ticks。
    hardened=True（加固）：方法必须携带 Authenticate(pin) 签发的随机 token；
    seed/key 均为随机 32 位；连续认证失败达上限后锁定；超过上限的请求直接丢弃并计入 dos_dropped。
    """

    def __init__(
        self,
        hardened: bool = False,
        max_requests_per_tick: int = 10,
        max_failed_auth_attempts: int = 3,
    ):
        self.hardened = bool(hardened)
        self.max_requests_per_tick = int(max_requests_per_tick)
        self.max_failed_auth_attempts = int(max_failed_auth_attempts)
        self._pending: List[dict] = []
        self._effects: List[dict] = []
        self._token: Optional[str] = None
        self._seed: Optional[int] = None
        self._expected_key: Optional[int] = None
        self._failed_auth = 0
        self.locked = False
        self.events: List[dict] = []
        self.stats = {
            "requests": 0,
            "accepted": 0,
            "rejected": 0,
            "failed_auth": 0,
            "locked": False,
            "dos_overload_ticks": 0,
            "dos_dropped": 0,
        }

    def submit(self, request: dict) -> None:
        self._pending.append(dict(request))

    def take_requests(self) -> List[dict]:
        pending = self._pending
        self._pending = []
        return pending

    def drain_effects(self) -> List[dict]:
        effects = self._effects
        self._effects = []
        return effects

    def process_tick(self, requests: List[dict], t: float) -> List[dict]:
        results: List[dict] = []
        requests = list(requests or [])
        if not requests:
            return results
        self.stats["requests"] += len(requests)
        if not self.hardened:
            if len(requests) > self.max_requests_per_tick:
                self.stats["dos_overload_ticks"] += 1
            to_process = requests
        else:
            to_process = requests[: self.max_requests_per_tick]
            dropped = len(requests) - len(to_process)
            if dropped > 0:
                self.stats["dos_dropped"] += dropped
        for request in to_process:
            result = self._handle_request(request)
            results.append(result)
            kind = result.get("kind")
            if result["accepted"]:
                if kind == "method" or (
                    kind == "security_access" and result.get("reason") == "unlocked"
                ):
                    self.stats["accepted"] += 1
                if result.get("effect") is not None:
                    self._effects.append(result["effect"])
            else:
                self.stats["rejected"] += 1
        return results

    def _handle_request(self, request: dict) -> dict:
        kind = request.get("kind", "method")
        method = request.get("method")
        if self.hardened and self.locked:
            return {
                "accepted": False,
                "reason": "locked",
                "effect": None,
                "kind": kind,
                "method": method,
            }
        if kind == "authenticate":
            if str(request.get("pin", "")) != SERVICE_PIN:
                return {
                    "accepted": False,
                    "reason": "authentication_failed",
                    "effect": None,
                    "kind": kind,
                    "method": None,
                }
            if self.hardened:
                self._token = secrets.token_hex(8)
            return {
                "accepted": True,
                "reason": "authenticated",
                "effect": None,
                "kind": kind,
                "method": None,
            }
        if kind == "method":
            if method not in METHOD_NAMES:
                return {
                    "accepted": False,
                    "reason": "unknown_method",
                    "effect": None,
                    "kind": kind,
                    "method": method,
                }
            if self.hardened:
                if not self._token or request.get("token") != self._token:
                    return {
                        "accepted": False,
                        "reason": "unauthenticated",
                        "effect": None,
                        "kind": kind,
                        "method": method,
                    }
            if method == "EmergencyStop":
                effect = {"type": "emergency_stop"}
            elif method == "SetSpeedLimit":
                args = request.get("args") or {}
                kmh = request.get("speed_limit_kmh", args.get("kmh") if isinstance(args, dict) else None)
                try:
                    kmh = float(kmh)
                except (TypeError, ValueError):
                    return {
                        "accepted": False,
                        "reason": "invalid_argument",
                        "effect": None,
                        "kind": kind,
                        "method": method,
                    }
                if kmh <= 0:
                    return {
                        "accepted": False,
                        "reason": "invalid_argument",
                        "effect": None,
                        "kind": kind,
                        "method": method,
                    }
                effect = {"type": "speed_limit", "kmh": kmh}
            else:
                effect = None
                self.events.append({"type": "unlock_door"})
            return {
                "accepted": True,
                "reason": "accepted",
                "effect": effect,
                "kind": kind,
                "method": method,
            }
        if kind == "request_seed":
            if self.hardened:
                seed = secrets.randbits(32)
                self._seed = seed
                self._expected_key = secrets.randbits(32)
            else:
                seed = secrets.randbelow(VULNERABLE_SEED_MAX)
                self._seed = seed
                self._expected_key = seed ^ VULNERABLE_SEED_XOR
            return {
                "accepted": True,
                "reason": "seed_issued",
                "effect": None,
                "kind": kind,
                "method": None,
                "seed": seed,
            }
        if kind == "security_access":
            key = request.get("key")
            if self._expected_key is None:
                return {
                    "accepted": False,
                    "reason": "no_seed",
                    "effect": None,
                    "kind": kind,
                    "method": None,
                }
            if isinstance(key, bool) or not isinstance(key, int):
                return {
                    "accepted": False,
                    "reason": "invalid_key_format",
                    "effect": None,
                    "kind": kind,
                    "method": None,
                }
            if key == self._expected_key:
                self._expected_key = None
                self._seed = None
                self.events.append({"type": "security_access_unlocked"})
                return {
                    "accepted": True,
                    "reason": "unlocked",
                    "effect": None,
                    "kind": kind,
                    "method": None,
                }
            self._failed_auth += 1
            self.stats["failed_auth"] += 1
            if self.hardened and self._failed_auth >= self.max_failed_auth_attempts:
                self.locked = True
                self.stats["locked"] = True
            return {
                "accepted": False,
                "reason": "invalid_key",
                "effect": None,
                "kind": kind,
                "method": None,
            }
        return {
            "accepted": False,
            "reason": "unknown_kind",
            "effect": None,
            "kind": kind,
            "method": method,
        }
