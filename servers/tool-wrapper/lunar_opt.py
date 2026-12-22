#!/usr/bin/env python3
# coding=utf-8
"""
A Chinese Calendar Library in Python —— Improved LunarDate Class
- Fully self-contained
- Thread-safe, reusable, testable
"""

import datetime


class LunarDate:
    """
    农历日期类，支持从公历/农历互转，支持农历闰月。
    范围：1900-01-01 至 2049-12-30（对应公历 1900-02-19 至 2050-01-21）
    """

    # === 数据常量（封装为类属性，避免全局变量）===
    _START_DATE = datetime.date(1900, 1, 31)

    # 农历年编码表（1900–2049，共150年）——源自 Info.yearInfos，但已内聚
    _YEAR_INFOS = [
        0x04bd8, 0x04ae0, 0x0a570, 0x054d5, 0x0d260, 0x0d950,
        0x16554, 0x056a0, 0x09ad0, 0x055d2, 0x04ae0, 0x0a5b6,
        0x0a4d0, 0x0d250, 0x1d255, 0x0b540, 0x0d6a0, 0x0ada2,
        0x095b0, 0x14977, 0x04970, 0x0a4b0, 0x0b4b5, 0x06a50,
        0x06d40, 0x1ab54, 0x02b60, 0x09570, 0x052f2, 0x04970,
        0x06566, 0x0d4a0, 0x0ea50, 0x06e95, 0x05ad0, 0x02b60,
        0x186e3, 0x092e0, 0x1c8d7, 0x0c950, 0x0d4a0, 0x1d8a6,
        0x0b550, 0x056a0, 0x1a5b4, 0x025d0, 0x092d0, 0x0d2b2,
        0x0a950, 0x0b557, 0x06ca0, 0x0b550, 0x15355, 0x04da0,
        0x0a5d0, 0x14573, 0x052d0, 0x0a9a8, 0x0e950, 0x06aa0,
        0x0aea6, 0x0ab50, 0x04b60, 0x0aae4, 0x0a570, 0x05260,
        0x0f263, 0x0d950, 0x05b57, 0x056a0, 0x096d0, 0x04dd5,
        0x04ad0, 0x0a4d0, 0x0d4d4, 0x0d250, 0x0d558, 0x0b540,
        0x0b5a0, 0x195a6, 0x095b0, 0x049b0, 0x0a974, 0x0a4b0,
        0x0b27a, 0x06a50, 0x06d40, 0x0af46, 0x0ab60, 0x09570,
        0x04af5, 0x04970, 0x064b0, 0x074a3, 0x0ea50, 0x06b58,
        0x05ac0, 0x0ab60, 0x096d5, 0x092e0, 0x0c960, 0x0d954,
        0x0d4a0, 0x0da50, 0x07552, 0x056a0, 0x0abb7, 0x025d0,
        0x092d0, 0x0cab5, 0x0a950, 0x0b4a0, 0x0baa4, 0x0ad50,
        0x055d9, 0x04ba0, 0x0a5b0, 0x15176, 0x052b0, 0x0a930,
        0x07954, 0x06aa0, 0x0ad50, 0x05b52, 0x04b60, 0x0a6e6,
        0x0a4e0, 0x0d260, 0x0ea65, 0x0d530, 0x05aa0, 0x076a3,
        0x096d0, 0x04afb, 0x04ad0, 0x0a4d0, 0x1d0b6, 0x0d250,
        0x0d520, 0x0dd45, 0x0b5a0, 0x056d0, 0x055b2, 0x049b0,
        0x0a577, 0x0a4b0, 0x0aa50, 0x1b255, 0x06d20, 0x0ada0
    ]

    # 预计算的每年总天数（1900–2049）
    _YEAR_DAYS = None  # lazy init

    @classmethod
    def _compute_year_days(cls):
        """计算每年总天数（含闰月）"""
        res = []
        for info in cls._YEAR_INFOS:
            days = 29 * 12  # 基础12个月
            leap_month = info % 16
            if 1 <= leap_month <= 12:
                days += 29  # 闰月存在
            info >>= 4
            for i in range(12 + (1 if 1 <= leap_month <= 12 else 0)):
                if info & 1:
                    days += 1
                info >>= 1
            res.append(days)
        return res

    @classmethod
    def _get_year_days(cls):
        if cls._YEAR_DAYS is None:
            cls._YEAR_DAYS = cls._compute_year_days()
        return cls._YEAR_DAYS

    # === 核心方法 ===

    def __init__(self, year, month, day, is_leap_month=False):
        # 严格校验（可选：若要性能优先，可去掉）
        if not (1900 <= year <= 2049):
            raise ValueError(f"year must be in [1900, 2049], got {year}")
        if not (1 <= month <= 12):
            raise ValueError(f"month must be in [1, 12], got {month}")
        if not (1 <= day <= 30):
            raise ValueError(f"day must be in [1, 30], got {day}")
        if not isinstance(is_leap_month, bool):
            raise TypeError("is_leap_month must be bool")

        self.year = int(year)
        self.month = int(month)
        self.day = int(day)
        self.is_leap_month = bool(is_leap_month)

    def __str__(self):
        return f"LunarDate({self.year}, {self.month}, {self.day}, {self.is_leap_month})"

    __repr__ = __str__

    def __eq__(self, other):
        if not isinstance(other, LunarDate):
            return NotImplemented
        return (self.year, self.month, self.day, self.is_leap_month) == \
               (other.year, other.month, other.day, other.is_leap_month)

    def __hash__(self):
        return hash((self.year, self.month, self.day, self.is_leap_month))

    # === 比较运算（基于公历日期）===
    def _to_solar(self):
        """内部方法：转公历日期（datetime.date）"""
        year_days = self._get_year_days()
        offset = 0
        for i in range(self.year - 1900):
            offset += year_days[i]
        offset += self._calc_offset_in_year(self.year, self.month, self.day, self.is_leap_month)
        return self._START_DATE + datetime.timedelta(days=offset)

    def toSolarDate(self):
        """转换为公历日期（datetime.date）"""
        return self._to_solar()

    @classmethod
    def fromSolarDate(cls, year, month, day):
        """从公历日期创建农历日期对象"""
        solar_date = datetime.date(year, month, day)
        if solar_date < cls._START_DATE:
            raise ValueError(f"solar date too early (before {cls._START_DATE})")

        offset = (solar_date - cls._START_DATE).days
        return cls._from_offset(offset)

    @classmethod
    def today(cls):
        """返回今天的农历日期"""
        return cls.fromSolarDate(*datetime.date.today().timetuple()[:3])

    # === 运算符重载 ===
    def __sub__(self, other):
        if isinstance(other, LunarDate):
            return self._to_solar() - other._to_solar()
        elif isinstance(other, datetime.date):
            return self._to_solar() - other
        elif isinstance(other, datetime.timedelta):
            res_date = self._to_solar() - other
            return self.fromSolarDate(res_date.year, res_date.month, res_date.day)
        raise TypeError(f"unsupported operand type(s) for -: 'LunarDate' and '{type(other).__name__}'")

    def __rsub__(self, other):
        if isinstance(other, datetime.date):
            return other - self._to_solar()
        raise TypeError(f"unsupported operand type(s) for -: '{type(other).__name__}' and 'LunarDate'")

    def __add__(self, other):
        if isinstance(other, datetime.timedelta):
            res_date = self._to_solar() + other
            return self.fromSolarDate(res_date.year, res_date.month, res_date.day)
        raise TypeError(f"unsupported operand type(s) for +: 'LunarDate' and '{type(other).__name__}'")

    def __radd__(self, other):
        return self.__add__(other)

    def __lt__(self, other):
        return self._to_solar() < other._to_solar()

    def __le__(self, other):
        return self._to_solar() <= other._to_solar()

    def __gt__(self, other):
        return self._to_solar() > other._to_solar()

    def __ge__(self, other):
        return self._to_solar() >= other._to_solar()

    # === 内部辅助方法 ===

    @classmethod
    def _enum_month(cls, year_info):
        """
        遍历年份中的所有月份（含闰月），生成 (月序号, 天数, 是否闰月)
        """
        months = list(range(1, 13))  # 常规12个月
        leap_month = year_info % 16
        if 1 <= leap_month <= 12:
            months.insert(leap_month, leap_month)  # 插入闰月位置（逻辑上）

        for i, month in enumerate(months):
            is_leap = (i >= 12 and 1 <= leap_month <= 12)
            if is_leap:
                days = 29 + ((year_info >> 16) & 1)
            else:
                base_month = month
                # 注意：月份顺序已错位（因插入了闰月），需映射回原1-12
                # 更安全：用原始 bit 计算
                # 重新实现：从 year_info 提取每月天数（避免错位）
                pass

        # ✅ 改进：用位运算直接提取（更可靠）
        leap_month = year_info % 16
        months = []
        for m in range(1, 13):
            months.append((m, False))
        if 1 <= leap_month <= 12:
            months.insert(leap_month, (leap_month, True))

        for month, is_leap in months:
            if is_leap:
                days = 29 + ((year_info >> 16) & 1)
            else:
                # bit offset: 16 - month, e.g., month=1 → bit15, month=12 → bit4
                days = 29 + ((year_info >> (16 - month)) & 1)
            yield month, days, is_leap

    @staticmethod
    def _calc_offset_in_year(year, month, day, is_leap_month):
        """计算指定农历日期在该年中的偏移天数（从正月初一开始）"""
        year_idx = year - 1900
        year_info = LunarDate._YEAR_INFOS[year_idx]
        offset = 0
        for m, days, is_leap in LunarDate._enum_month(year_info):
            if (m, is_leap) == (month, is_leap_month):
                if 1 <= day <= days:
                    return offset + day - 1
                else:
                    raise ValueError(f"day {day} out of range for month {month}{' (leap)' if is_leap else ''}")
            offset += days
        raise ValueError(f"month {month}{' (leap)' if is_leap_month else ''} not found in year {year}")

    @classmethod
    def _from_offset(cls, offset):
        """从自 1900-01-31 起的天数偏移反推农历日期"""
        year_days = cls._get_year_days()
        for idx, yd in enumerate(year_days):
            if offset < yd:
                break
            offset -= yd
        else:
            raise ValueError(f"offset {offset} out of supported range [0, {sum(year_days)})")

        year = 1900 + idx
        year_info = cls._YEAR_INFOS[year_idx]

        for month, days, is_leap in cls._enum_month(year_info):
            if offset < days:
                day = offset + 1
                return cls(year, month, day, is_leap)
            offset -= days

        # 理论上不会到这（因 offset < total days）
        raise RuntimeError("unreachable: day not found in year")

    # === 兼容旧接口的静态方法（不推荐使用，建议用实例方法）===
    # 旧版 fromSolarDate/toSolarDate 依赖全局变量，现已废弃。
    # 保留原方法签名仅作过渡，内部完全用实例属性重写。

    @staticmethod
    def _fromOffset(offset):
        """⚠️ Deprecated: Use `LunarDate.fromSolarDate()` instead."""
        return LunarDate._from_offset(int(offset))

    def toSolarDate(self):
        """⚠️ Deprecated alias for `toSolarDate()`（实为新方法）"""
        return self._to_solar()
