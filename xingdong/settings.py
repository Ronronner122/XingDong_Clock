"""闹钟时间校验和本地配置。"""

import json
import os
import re
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4


def validate_alarm(time_text, count_text):
    time_text = time_text.strip()
    count_text = count_text.strip()
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", time_text):
        raise ValueError("请输入 24 小时时间，例如 07:30。")
    if not re.fullmatch(r"[0-9]{1,2}", count_text) or not 1 <= int(count_text) <= 99:
        raise ValueError("动作次数请输入 1 至 99 之间的整数。")
    return time_text, int(count_text)


@dataclass(frozen=True)
class ScheduledAlarm:
    alarm_id: str
    scheduled_at: datetime
    target_count: int


@dataclass(frozen=True)
class AlarmSettings:
    time_text: str = "07:30"
    target_count: int = 3
    alarms: tuple[ScheduledAlarm, ...] = ()

    def schedule(self, time_text, count_text, now, alarm_id=None):
        """新增一次性闹钟，或替换同一 ID 的闹钟。"""
        time_text, target = validate_alarm(time_text, count_text)
        hour, minute = map(int, time_text.split(":"))
        due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if due <= now:
            due += timedelta(days=1)

        if alarm_id is None:
            alarms = (*self.alarms, ScheduledAlarm(uuid4().hex, due, target))
        else:
            replacement = ScheduledAlarm(alarm_id, due, target)
            alarms = tuple(
                replacement if alarm.alarm_id == alarm_id else alarm for alarm in self.alarms
            )
        return AlarmSettings(time_text, target, alarms)

    def remove(self, alarm_id):
        return replace(self, alarms=tuple(alarm for alarm in self.alarms if alarm.alarm_id != alarm_id))

    def discard_expired(self, now):
        return replace(self, alarms=tuple(alarm for alarm in self.alarms if alarm.scheduled_at > now))

    def next_due(self, now):
        # min 对相同的时间返回最早保存的那条。
        first = min(self.alarms, key=lambda alarm: alarm.scheduled_at, default=None)
        return first if first is not None and first.scheduled_at <= now else None


class SettingsStore:
    def __init__(self, path):
        self.path = path

    def load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            time_text, target = validate_alarm(data["time_text"], str(data["target_count"]))
            if "alarms" in data:
                alarms = tuple(self._read_alarm(item) for item in data["alarms"])
                if len({alarm.alarm_id for alarm in alarms}) != len(alarms):
                    raise ValueError("闹钟编号重复")
            elif data["scheduled_at"] is not None:
                # 从旧版的一条闹钟迁移，日期和次数照原设置读取。
                old_alarm = self._read_alarm({
                    "alarm_id": uuid4().hex,
                    "scheduled_at": data["scheduled_at"],
                    "target_count": target,
                })
                if old_alarm.scheduled_at.strftime("%H:%M") != time_text:
                    raise ValueError("配置中的闹钟时间无效")
                alarms = (old_alarm,)
            else:
                alarms = ()
            return AlarmSettings(time_text, target, alarms), ""
        except FileNotFoundError:
            return AlarmSettings(), ""
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            return AlarmSettings(), "无法读取上次设置。请重新设置闹钟。"

    @staticmethod
    def _read_alarm(item):
        alarm_id = item["alarm_id"]
        if not isinstance(alarm_id, str) or not alarm_id:
            raise ValueError("闹钟编号无效")
        due = datetime.fromisoformat(item["scheduled_at"])
        if due.tzinfo is not None:
            raise ValueError("配置中的闹钟时间无效")
        _, count = validate_alarm("00:00", str(item["target_count"]))
        return ScheduledAlarm(alarm_id, due, count)

    def save(self, settings):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "time_text": settings.time_text,
            "target_count": settings.target_count,
            "alarms": [
                {
                    "alarm_id": alarm.alarm_id,
                    "scheduled_at": alarm.scheduled_at.isoformat(),
                    "target_count": alarm.target_count,
                }
                for alarm in settings.alarms
            ],
        }
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=self.path.parent, delete=False
        ) as temp:
            temporary = Path(temp.name)
            try:
                json.dump(data, temp, ensure_ascii=False, indent=2)
            except Exception:
                temp.close()
                temporary.unlink(missing_ok=True)
                raise
        try:
            temporary.replace(self.path)
        finally:
            temporary.unlink(missing_ok=True)


def settings_path(demo):
    folder = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".xingdong")
    name = "demo-settings.json" if demo else "settings.json"
    return folder / "XingDong" / name
