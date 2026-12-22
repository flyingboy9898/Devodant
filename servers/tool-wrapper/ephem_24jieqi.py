# This file is for luna time that has to be in Chinese.
from ephem import *
import math
import datetime

jieqi=["春分", "清明", "谷雨", "立夏", "小满", "芒种",
       "夏至", "小暑", "大暑", "立秋", "处暑", "白露",
       "秋分", "寒露", "霜降", "立冬", "小雪", "大雪",
       "冬至", "小寒", "大寒", "立春", "雨水", "惊蛰"]

# 计算黄经
def ecliptic_lon(jd_utc):
    s=Sun(jd_utc)
    equ=Equatorial(s.ra, s.dec, epoch=jd_utc)
    e=Ecliptic(equ)
    return e.lon  # 返回黄经

# 根据时间求太阳黄经，计算到了第几个节气，春分序号为0
def sta(jd):
    e=ecliptic_lon(jd)
    n=int(e*180.0/math.pi/15)
    return n

# 根据当前时间，求下个节气的发生时间
def iteration(jd, sta):
    s1=sta(jd)
    s0=s1
    dt=1.0
    while True:
        jd += dt
        s=sta(jd)
        if s0 != s:
            s0 = s
            dt = -dt/2
        if abs(dt) < 0.0000001 and s != s1:
            break
    return jd

# 从当前时间连续输出n个节气
def jq(solar_term):
    jq_list = []
    jd = Date(datetime.datetime.now())
    e = ecliptic_lon(jd)
    n = int(e*180.0/math.pi/15)+1
    for i in range(24):
        if n >= 24 :
            n -= 24
        jd = iteration(jd, sta)
        d = Date(jd+1/3).tuple()
        jq_list.append("{0}-{1:02d}-{2:02d} {3}: {4:02d}:{5:02d}:{6:03.1f}".format(d[0], d[1], d[2], jieqi[n], d[3], d[4], d[5]))
        #print("{0}-{1:02d}-{2:02d} {3}: {4:02d}:{5:02d}:{6:03.1f}".format(d[0], d[1], d[2], jieqi[n], d[3], d[4], d[5]))
        n += 1
    for l in jq_list:
        if solar_term in l:
            break

    return l.split(" ")[0]
        
#jq(12)
