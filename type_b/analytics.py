"""Measured quota history and time-based reference pace."""

from bisect import bisect_left
from datetime import datetime
import math
import time
import tkinter as tk
from type_b import quick

if __package__:
    from .forecast import comparable, rolling_deadline, same_deadline, stable_readings
else:
    from forecast import comparable, rolling_deadline, same_deadline, stable_readings


GAP = 3600


def _date(stamp):
    return datetime.fromtimestamp(stamp).strftime('%m-%d %H:%M') if stamp else '—'


def _history(points, start, end):
    return sorted((stamp, value, reset) for stamp, (value, reset) in points
                  if start <= stamp <= end and value is not None)


def _bars(points, start, end, count):
    """Last actual reading per time bin. Never fill gaps from a prior cycle."""
    result = {}
    for point in points:
        if start <= point[0] <= end:
            index = min(count-1, int((point[0]-start)*count/(end-start)))
            if index not in result or result[index][0] < point[0]:
                result[index] = point
    return result


def _reset_between(previous, current):
    stamp, _, reset = previous
    next_stamp, _, next_reset = current
    if reset and stamp < reset <= next_stamp:
        return reset
    if reset and next_reset and not same_deadline(reset, next_reset) and not rolling_deadline(previous, current):
        return next_stamp
    return None


def _usage_bins(points, start, end, count):
    """Attribute each measured drop to its observation time, in percentage points."""
    totals = {}
    points = stable_readings(points)
    for previous, current in zip(points, points[1:]):
        stamp = current[0]
        if previous[0] < start or stamp > end or not comparable(previous, current):
            continue
        index = min(count - 1, int((stamp - start) * count / (end - start)))
        totals[index] = totals.get(index, 0) + previous[1] - current[1]
    return totals


def _reference_periods(points, start, end, duration):
    """Clip inferred cycle references at detected cycle boundaries."""
    boundary = start
    for previous, current in zip(points, points[1:]):
        deadline = previous[2]
        marker = _reset_between(previous, current)
        if rolling_deadline(previous, current):
            continue
        if marker is not None or not same_deadline(deadline, current[2]):
            stop = marker if marker is not None else current[0]
            if deadline:
                yield max(boundary, deadline - duration), min(stop, deadline), deadline
            boundary = stop
    deadline = points[-1][2]
    if deadline:
        yield max(boundary, deadline - duration), min(end, deadline), deadline


def _label(parent, app, text, size=10, color=None, bold=False):
    return tk.Label(parent, text=text, bg=parent['bg'], fg=color or app.text,
                    font=('Microsoft YaHei UI', size, 'bold' if bold else 'normal'))


def _forecast_rows(app, key, now, outlook):
    """Explain the current cycle independently of the selected chart range."""
    tr = app.tr
    if (quick.unlimited(app, key) or app.data.get(key) is None
            or (app.data.get(key + '_reset') or 0) <= now):
        return []
    details = []
    if outlook.risk:
        details.append(outlook.risk)
    if outlook.pace is not None:
        details.append(tr(f'近期每小时消耗 {outlook.pace:.2f} 个百分点',
                          f'Recent use {outlook.pace:.2f} pp/h'))
    if key == 'weekly' and outlook.daily is not None:
        details.append(tr(f'日均可用 {outlook.daily:.1f} 个百分点',
                          f'Daily budget {outlook.daily:.1f} pp'))

    report = outlook.report
    robust = report.model == 'robust'
    model = tr('稳健模型', 'Robust model') if robust else tr('基准模型', 'Baseline model')
    error = report.robust_mae if robust else report.baseline_mae
    backtest = tr(f'30 分钟预测回测 {report.count} 次', f'30 min backtest · n = {report.count}')
    accuracy = (tr(f'平均绝对误差 {error:.2f} 个百分点', f'Mean absolute error {error:.2f} pp')
                if report.count and error is not None else tr('暂无误差数据', 'Error unavailable'))
    return [line for line in (' · '.join(details), ' · '.join((model, backtest, accuracy))) if line]


def render(parent, app):
    tr, s = app.tr, app.s
    default_cycle = 10080 if app.data.get('five_hour') is None and app.data.get('weekly') is not None else 300
    cycle = getattr(app, 'analytics_cycle', default_cycle)
    days = getattr(app, 'analytics_days', 1)
    show_pace = getattr(app, 'analytics_pace', True)
    mode = getattr(app, 'analytics_mode', 'trend')
    usage = mode == 'usage'
    bars = mode != 'trend'
    count = 24 if days == 1 else 28
    color = app.lav if cycle == 10080 else app.mint
    key = 'weekly' if cycle == 10080 else 'five_hour'
    now = time.time()
    start = now - days * 86400
    points = _history(app.history.get(cycle, []), start, now)
    if usage:
        count = 24 if days == 1 else 7
    totals = _usage_bins(points, start, now, count) if usage else {}
    resets = sorted({marker for previous, current in zip(points, points[1:])
                     if (marker := _reset_between(previous, current)) is not None})

    def select(attr, value):
        setattr(app, attr, value)
        app.redraw()

    header = tk.Frame(parent, bg=app.bg)
    header.pack(fill='x', pady=(0, s(10)))
    controls = tk.Frame(header, bg=app.bg)
    controls.pack(side='left')
    previous_attr = None
    for title, attr, value, selected in (
        (tr('5 小时', '5 hours'), 'analytics_cycle', 300, cycle == 300),
        (tr('每周', 'Weekly'), 'analytics_cycle', 10080, cycle == 10080),
        (tr('逐小时', 'Hourly') if usage else tr('近 24h', '24h'), 'analytics_days', 1, days == 1),
        (tr('逐日', 'Daily') if usage else tr('近 7d', '7d'), 'analytics_days', 7, days == 7),
        (tr('趋势', 'Trend'), 'analytics_mode', 'trend', not bars),
        (tr('柱状', 'Bars'), 'analytics_mode', 'bars', mode == 'bars'),
        (tr('用量', 'Usage'), 'analytics_mode', 'usage', usage),
        (tr('参考线', 'Pace'), 'analytics_pace', not show_pace, show_pace and not bars),
    ):
        if bars and attr == 'analytics_pace':
            continue
        if previous_attr != attr:
            group = tk.Frame(controls, bg=app.border, padx=s(1), pady=s(1))
            group.pack(side='left', padx=(s(9) if previous_attr else 0, 0))
        previous_attr = attr
        tab = tk.Button(group, text=title, command=lambda a=attr, v=value: select(a, v),
                        bg=color if selected else app.surface,
                        fg=app.bg if selected else app.muted, activebackground=app.border,
                        activeforeground=app.text, relief='flat', bd=0, padx=s(8), pady=s(5),
                        font=('Microsoft YaHei UI', 10), cursor='hand2')
        tab.pack(side='left')
        if not selected:
            tab.bind('<Enter>', lambda _, b=tab:b.configure(bg=app.elevated,fg=app.text))
            tab.bind('<Leave>', lambda _, b=tab:b.configure(bg=app.surface,fg=app.muted))

    remaining = app.data.get(key)
    reset = app.data.get(key + '_reset')
    unmetered = quick.unlimited(app,key)
    remaining_time = tr('无需重置','No reset') if unmetered else '—'
    if reset and reset > now:
        hours, minutes = divmod(int((reset - now + 59) // 60), 60)
        remaining_time = tr(f'{hours} 小时 {minutes} 分', f'{hours}h {minutes}m')
    metrics = tk.Frame(parent, bg=app.surface)
    metrics.pack(fill='x', pady=(0, s(10)))
    for index, (title, value, tone) in enumerate((
        (tr('剩余额度', 'Remaining'), '∞' if unmetered else '—' if remaining is None else f'{remaining:g}%', color),
        (tr('本周期已用', 'Used this cycle'), '—' if remaining is None else f'{100 - remaining:g}%', app.text),
        (tr('距重置', 'Until reset'), remaining_time, app.text),
    )):
        metrics.columnconfigure(index, weight=1, uniform='metrics')
        group = tk.Frame(metrics, bg=app.surface)
        group.grid(row=0, column=index, sticky='nsew', padx=s(14), pady=s(10))
        _label(group, app, title, color=app.muted).pack(anchor='w')
        _label(group, app, value, 17, tone, True).pack(anchor='w')
    insight = tk.Frame(metrics,bg=app.elevated,padx=s(13),pady=s(5))
    insight.grid(row=1,columnspan=3,sticky='ew')
    summary = tk.Frame(insight,bg=insight['bg'])
    summary.pack(fill='x')
    outlook = quick.insight(app,key,now)
    estimate = outlook.text
    _label(summary,app,tr('可用时长估算','Estimated runway'),9,app.muted).pack(side='left')
    _label(summary,app,estimate,9,color,True).pack(side='left',padx=s(10))
    if usage:
        total = f'{sum(totals.values()):g}' if totals else '—'
        _label(summary,app,tr(f'观测用量合计  {total} 个百分点', f'Observed total  {total} pp'),
               9,app.text).pack(side='right')
    for line in _forecast_rows(app,key,now,outlook):
        label = _label(insight,app,line,9,app.muted)
        label.configure(anchor='w',justify='left',wraplength=s(540))
        label.pack(fill='x',pady=(s(2),0))

    card = tk.Frame(parent, bg=app.surface, highlightthickness=1, highlightbackground=app.border)
    card.pack(fill='x', pady=(0, s(10)))
    chart_header = tk.Frame(card, bg=app.surface)
    chart_header.pack(fill='x', padx=s(12), pady=(s(10), 0))
    title = (tr('观测到的用量 · 百分点', 'Observed usage · percentage points') if usage else
             tr('剩余额度 · 实测采样', 'Remaining quota · measured samples'))
    _label(chart_header, app, title,
           11, bold=True).pack(side='left')
    default = tr('悬停柱子查看', 'Hover over a bar') if bars else tr('悬停采样点查看', 'Hover over a sample')
    readout = _label(chart_header, app, default, 9, color)
    readout.pack(side='right')
    chart = tk.Canvas(card, bg=app.surface, height=s(219), highlightthickness=0)
    chart.pack(fill='x', padx=s(10))
    hours = 1 if days == 1 else 6
    legend = (tr(f'每 {hours} 小时取最后一次剩余额度 · 空白为无采样 · 短横线为 0%',
                 f'Last remaining quota per {hours}h · Blank = no sample · Dash = 0%')
              if bars else tr('实线  实测 · 斜虚线  匀速参考 · 金色竖线  重置 · 缺失区间留空',
                              'Solid  Measured · Dashed  Pace · Gold  Reset · Blank  Missing'))
    if usage:
        legend = tr('按降幅被观测的时间累计 · 跨周期或超过 1 小时的间隔略过 · 空白为无可比采样',
                    'Drops counted when observed · Resets and gaps over 1h excluded · Blank = no comparable samples')
    legend_label = _label(card, app, legend, 9, app.muted)
    legend_label.pack(anchor='w', padx=s(12), pady=(0, s(10)))

    plotted = []
    bounds = []

    def draw(event):
        legend_label.configure(wraplength=max(1,event.width-s(6)),justify='left')
        chart.delete('all')
        plotted.clear()
        left, right = s(46), event.width - s(31)
        top, bottom = s(23 if usage and count==7 else 15), event.height - s(28)
        if right <= left or bottom <= top:
            return
        bounds[:] = [left, top, right, bottom]
        if not points or (usage and not totals):
            message = (tr('该时段暂无可比采样', 'No comparable samples in this time range') if usage
                       else tr('该时段暂无历史采样', 'No history in this time range'))
            chart.create_rectangle(left, top, right, bottom, outline=app.border, dash=(4, 4))
            chart.create_text((left + right) / 2, (top + bottom) / 2,
                              text=message, fill=app.muted, font=('Microsoft YaHei UI', 11))
            readout.configure(text='')
            return

        def x(stamp):
            return left + (stamp - start) / (now - start) * (right - left)

        maximum = max(4, 4 * math.ceil(max(totals.values(), default=0) / 4)) if usage else 100

        def y(value):
            return bottom - value / maximum * (bottom - top)

        for value in range(0, maximum + 1, maximum // 4):
            chart.create_line(left, y(value), right, y(value), fill=app.border, dash=(2, 3) if value not in (0, maximum) else ())
            chart.create_text(left - s(6), y(value), text=str(value) if usage else f'{value}%', anchor='e',
                              fill=app.muted, font=('Microsoft YaHei UI', 9))
        for tick in range(5):
            stamp = start + (now - start) * tick / 4
            label = datetime.fromtimestamp(stamp).strftime('%H:%M' if days == 1 else '%m-%d')
            chart.create_text(x(stamp), bottom + s(14), text=label, fill=app.muted,
                              font=('Microsoft YaHei UI', 9))

        if bars:
            step = (right-left)/count
            series = ({i: (start + i * (now-start)/count, v, None) for i, v in totals.items()}
                      if usage else _bars(points,start,now,count))
            for index, (stamp, value, deadline) in sorted(series.items()):
                px, py = left+(index+.5)*step, y(value)
                half = min(s(21),step*.32)
                chart.create_rectangle(px-half, min(py,bottom-s(2)), px+half, bottom,
                                       fill=color if value else app.muted, outline='')
                if count==7 and value:
                    chart.create_text(px,py-s(10),text=f'{value:g}',fill=app.text,
                                      font=('Segoe UI',9,'bold'))
                plotted.append((px, py, stamp, value, deadline))
            return

        timestamps = [start, *(point[0] for point in points), now]
        for a, b in zip(timestamps, timestamps[1:]):
            if b - a > GAP:
                chart.create_rectangle(x(a), top, x(b), bottom, fill=app.bg,
                                       stipple='gray25', outline='')

        if show_pace:
            duration = cycle * 60
            for a, b, deadline in _reference_periods(points, start, now, duration):
                if a < b:
                    chart.create_line(x(a), y(100 * (deadline - a) / duration),
                                      x(b), y(100 * (deadline - b) / duration),
                                      fill=app.muted, dash=(s(4), s(4)))

        for marker in resets:
            chart.create_line(x(marker), top, x(marker), bottom, fill=app.gold,
                              dash=(s(3), s(3)), width=s(1))
        previous = None
        for i,point in enumerate(points):
            stamp, value, deadline = point
            px, py = x(stamp), y(value)
            if previous and stamp - previous[0] <= GAP and not _reset_between(previous, point):
                old_x, old_y = x(previous[0]), y(previous[1])
                chart.create_line(old_x, old_y, px, old_y, px, py, fill=color, width=s(2))
            # Avoid drawing a solid chain of dots over dense step segments.
            if (not previous or i == len(points)-1 or stamp-previous[0] > GAP
                    or _reset_between(previous,point) or px-x(previous[0])>s(9)):
                r = s(2.5)
                chart.create_oval(px-r,py-r,px+r,py+r,fill=color,outline='')
            plotted.append((px, py, stamp, value, deadline))
            previous = point

    def clear(_event=None):
        chart.delete('hover')
        readout.configure(text=default if plotted else '')

    def hover(event):
        clear()
        if not plotted or not bounds:
            return
        left, top, right, bottom = bounds
        if not (left <= event.x <= right and top <= event.y <= bottom):
            return
        radius = (right-left)/(2*count) if bars else s(13)
        index = bisect_left(plotted, event.x - radius, key=lambda p: p[0])
        candidates = []
        end_index = bisect_left(plotted, event.x + radius, key=lambda p: p[0])
        for point in plotted[index:end_index]:
            if point[0] > event.x + radius:
                break
            candidates.append(point)
        if not candidates:
            return
        distance = lambda p: ((p[0]-event.x)**2, abs(p[1]-event.y))
        point = min(candidates, key=distance)
        px, py, stamp, value, deadline = point
        r = s(4)
        chart.create_line(px, top, px, bottom, fill=app.muted, dash=(2, 3), tags='hover')
        chart.create_oval(px - r, py - r, px + r, py + r, fill=color,
                          outline=app.text, tags='hover')
        if usage:
            readout.configure(text=tr(f'{_date(stamp)} 起 · {value:g} 个百分点',
                                      f'From {_date(stamp)} · {value:g} pp'))
            return
        readout.configure(text=tr(f'{_date(stamp)} · 剩余 {value:g}% · 重置 {_date(deadline)}',
                                   f'{_date(stamp)} · {value:g}% left · reset {_date(deadline)}'))

    chart.bind('<Configure>', draw)
    chart.bind('<Motion>', hover)
    chart.bind('<Leave>', clear)

    timeline = tk.Frame(parent, bg=app.surface, highlightbackground=app.border, highlightthickness=1)
    timeline.pack(fill='x')
    _label(timeline, app, tr('重置时间线', 'Reset timeline'), 11, bold=True).pack(
        anchor='w', padx=s(12), pady=(s(8), s(3)))
    row = tk.Frame(timeline, bg=app.surface)
    row.pack(fill='x', padx=s(12), pady=(0, s(8)))
    last = _date(resets[-1]) if resets else '—'
    for title, value in (
        (tr('最近检测到的重置', 'Last detected reset'), last),
        (tr('下次 5h 重置', 'Next 5h reset'),
         _date(app.data.get('five_hour_reset')) if (app.data.get('five_hour_reset') or 0) > now else '—'),
        (tr('下次周重置', 'Next weekly reset'),
         _date(app.data.get('weekly_reset')) if (app.data.get('weekly_reset') or 0) > now else '—'),
    ):
        group = tk.Frame(row, bg=app.surface)
        group.pack(side='left', fill='x', expand=True)
        _label(group, app, title, 9, app.muted).pack(anchor='w')
        _label(group, app, value, 11, app.gold).pack(anchor='w')
