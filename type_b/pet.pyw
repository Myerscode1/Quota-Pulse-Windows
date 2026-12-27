"""Type B companion using the existing monitor, hit targets and joint lifecycle."""
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
import mmap
import random
import sys
import time
from tkinter import messagebox, TclError


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from type_b import budget, pearl, art, director, exhausted, monitors, motion, peek, prefs, sprites, layer, quota_service, quota_bridge, soft_notice
from queue import SimpleQueue, Empty
from pet_visuals import overlay_position
from type_b import pet_ui
from type_b import context_usage

loader = SourceFileLoader("desktop_pet", str(HERE.parent / "desktop_pet.pyw"))
base = module_from_spec(spec_from_loader(loader.name, loader))
loader.exec_module(base)
base.QUOTA_DIR = HERE
POINTER_TIMEOUT = .12


class Dragon(base.DesktopPet):
    per_pixel = True
    embedded_alert = True  # The painter draws one bubble on the clickable canvas.
    surface = None
    dock = None
    empty = None
    empty_menu = False
    ignore_index = None
    ignored_questions = frozenset()
    shortcuts = None
    context_updates = None
    contexts = None
    context_notice = None
    hidden = False

    def start_quota(self, instance):
        self.bridge = quota_bridge.TrayBridge(instance.stop_name)
        self.service_updates = SimpleQueue()
        self.context_updates = SimpleQueue()
        self.context_alerts = context_usage.Alerts()
        context_usage.watch(self.stop,self.context_updates)
        self.latest_quota = None
        self.published_quota = None
        self.root.after(150, self.sync_quota)
        return quota_service.start(self.stop, self.service_updates.put)

    def sync_quota(self):
        if self.stop.is_set():
            return
        visible = self.bridge.visibility_request()
        if type(visible) is bool:
            self.set_visibility(visible)
        if self.bridge.refresh_requested():
            try:
                quota_service.request_refresh()
            except OSError:
                pass  # The periodic service will retry regardless of request IPC.
        try:
            while True:
                self.latest_quota = self.service_updates.get_nowait()
                # A logout and the next reading can arrive in one UI tick.
                # Apply both before drawing only the latest tray state.
                self.empty.observe(self.latest_quota, time.time())
        except Empty:
            pass
        status = quota_bridge.displayed(self.latest_quota, self.options["unlimited_if_missing"])
        self.notices.observe(status, self.options, time.time())
        status["logo"] = budget.logo_state(status, self.options, time.time(), self.snapshot.state == "working")
        status["theme"] = self.options["theme"]
        status["pet_visible"] = self.options.get("pet_visible", True)
        if self.context_updates is not None:
            try:
                while True:
                    self.contexts = self.context_updates.get_nowait()
                    alerts = self.context_alerts.check(self.contexts,self.options)
                    if alerts:
                        thread,row = min(alerts,key=lambda pair:pair[1]["margin"])
                        usage,estimate = context_usage.details(row,self.options.get("language")=="en")
                        self.context_notice = dict(at=time.time(),count=len(alerts),thread_id=thread,
                            chat=row["title"][:32],left=row["left"],usage=usage,estimate=estimate)
            except Empty:
                pass
            if self.context_notice and time.time()-self.context_notice["at"] < 15:
                status["context_notice"] = self.context_notice
        if self.published_quota != status:
            if self.shortcuts is not None and self.shortcuts.winfo_exists():
                pearl.update_mark(self.shortcuts.brand, status["logo"])
            self.bridge.publish(status)
            self.quota_updates.put(status)
            self.published_quota = status
        self.root.after(350, self.sync_quota)

    def __init__(self, root, instance):
        # An in-place client update can restore an explicitly docked pet.
        # Normal starts never infer docking from proximity to an edge.
        if len(sys.argv) == 3 and sys.argv[1] == "--resume-edge" and sys.argv[2] in ("left", "right"):
            self.dock = peek.Dock(sys.argv[2])
        self.approval = mmap.mmap(-1, 1, tagname=r"Local\QuotaPulseApproval")
        self.approval[0] = 0
        super().__init__(root, instance)
        # The status label can be wider than the sprite. Receive presses
        # on the fingertips in the outer columns of the layered window.
        self.canvas.pack_configure(fill="x")
        self.menu.insert_command(0, label="专注模式", command=self.toggle_focus)
        self.menu.insert_separator(1)
        self.menu.insert_command(1, label="移到下一台显示器", command=self.next_screen)
        self.menu.insert_command(2, label="隐藏桌宠", command=lambda: self.set_visibility(False))

    def update_interaction(self, details):
        # This is a pet-only choice. Keep the task list and Codex untouched.
        if details is not None and details.pending is not None:
            self.ignored_questions = self.ignored_questions.intersection(details.questions)
            details = details.without(self.ignored_questions)
        self.apply_attention(details)

    def apply_attention(self, details):
        super().update_interaction(details)
        # Approval controls don't identify a thread. Share just one bit.
        if details is not None and details.pending is not None:
            self.approval[0] = int(details.pending and not details.threads)

    def ignore_question(self, target):
        # The menu may still be open when the user answers or an approval arrives.
        self.drain_interactions()
        current = self.interaction_details
        if target is None or not current or current.dismissible() != target:
            return
        self.ignored_questions = self.ignored_questions.union((target,))
        self.apply_attention(current.without(self.ignored_questions))

    def update_status(self, snapshot):
        if (snapshot.state == "idle" and snapshot.outcome and self.snapshot.state == "working"
                and not self.interaction_pending and not self.options["reduced"]):
            self.cues.finish(snapshot.outcome, time.monotonic(), self.dock, self.motion.last_pose)
        super().update_status(snapshot)
        en = self.options["language"] == "en"
        light = self.options["theme"] == "light"
        if self.interaction_pending:
            if self.interaction_signal is not True:
                text = "Signal uncertain" if en else "待办未确认"
            elif self.attention_hint_until:
                text = "Unable to open chat" if en else "暂时无法打开对话"
            else:
                text = "Needs reply" if en else "等你处理"
            color = "#6047BD" if light else "#C1B4FF"
        elif snapshot.state == "unknown" or self.interaction_signal is None:
            text = ("Disconnected" if en else "监测失联") if snapshot.state == "unknown" else (
                "Signal uncertain" if en else "待办信号不确定")
            color = "#875610" if light else "#FFD693"
        elif snapshot.state == "working":
            text = f"{'Working' if en else '运行中'} · {snapshot.active}"
            color = "#126991" if light else "#92D6F9"
        elif snapshot.state == "interaction":
            text = "Needs reply" if en else "等待交互"
            color = "#875610" if light else "#FFD693"
        else:
            text = "Idle" if en else "待机"
            color = "#6047BD" if light else "#C1B4FF"
        self.caption.configure(text=text, fg=color)

    def render_quota(self, text):
        self.tooltip_text = text
        if not hasattr(self.tooltip, "card"):
            self.tooltip.card = pet_ui.QuotaCard(self.tooltip,self.options)
        self.tooltip.card.update(self.hover_rows())

    def hover_rows(self):
        rows = pet_ui.readings(self.quota_status,self.options,time.time())
        ranked = context_usage.ranked(self.contexts or {},self.options)
        hint = pet_ui.context_row(ranked,self.options)
        return rows + (hint,) if hint else rows

    def popup_bounds(self):
        placement = self.surface.placement() if self.surface else None
        if placement:
            pet, work = placement
            return ((pet.left, pet.top, pet.right, pet.bottom),
                    (work.left, work.top, work.right, work.bottom))
        x, y = self.root.winfo_rootx(), self.root.winfo_rooty()
        return ((x, y, x+self.root.winfo_width(), y+self.root.winfo_height()),
                (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight()))

    def position_quota(self):
        self.tooltip.update_idletasks()
        size = self.tooltip.winfo_reqwidth(), self.tooltip.winfo_reqheight()
        pet, work = self.popup_bounds()
        position = overlay_position(pet, work, size, above_first=True)
        if position is None:
            self.hide_quota()
        else:
            self.tooltip.card.draw(pet,position)
            layer.place_popup(self.tooltip,*position)

    def sprite_size(self):
        return sprites.W, sprites.H

    def load_animations(self, root):
        self.options = prefs.read()
        self.rest_since = time.monotonic()
        self.read_at = 0
        self.art = art.read()
        self.motion = motion.Motion(self.art)
        self.direction = "right"
        self.velocity = self.vertical = 0.
        self.pointer_at = self.rest_since
        self.roam_after = self.rest_since + 45
        self.excursion = None
        self.notices = soft_notice.Notices()
        self.empty = exhausted.Rest()
        self.cues = director.Director()
        self.painter = sprites.Painter()
        return self.painter.original

    def begin_drag(self, event):
        if self.surface:
            self.surface.set_lift(0)
        self.last_x, self.last_y = event.x_root, event.y_root
        self.pointer_at = self.press_at = time.monotonic()
        self.velocity = self.vertical = 0.
        self.interrupt_roam(self.pointer_at)
        super().begin_drag(event)
        placement = self.surface.placement() if self.surface else None
        if placement:
            rect, _ = placement
            self.drag_offset = event.x_root - rect.left, event.y_root - rect.top

    def drag(self, event):
        if self.dragging:
            now = time.monotonic()
            dx = event.x_root - self.last_x
            dy = event.y_root - self.last_y
            dt = max(.016, now - self.pointer_at)
            # After hovering, the old velocity is no longer part of this
            # movement. The pause itself isn't travel time either.
            if dt >= POINTER_TIMEOUT:
                self.velocity = self.vertical = 0.
                dt = motion.INTERVAL/1000
            elif dx*self.velocity < 0 and abs(dx) >= 4:
                self.velocity = 0.
            self.velocity = .55 * self.velocity + .45 * dx/dt
            self.vertical = .55 * self.vertical + .45 * dy/dt
            if abs(self.velocity) > 35:
                self.direction = "right" if self.velocity > 0 else "left"
            self.pointer_at, self.last_x, self.last_y = now, event.x_root, event.y_root
            if self.drag_moved or self.drag_threshold_crossed(event):
                self.drag_moved = True
                x = event.x_root - self.drag_offset[0]
                if self.dock:
                    if abs(event.x_root-self.press_position[0]) >= peek.RELEASE:
                        self.detach_for_drag(now)
                    else:
                        # A vertical slide changes only the height.
                        x = self.press_position[0] - self.drag_offset[0]
                self.move_pet(x, event.y_root - self.drag_offset[1])

    def detach_for_drag(self, now):
        # The edge cels are already cropped. Replace them at the boundary
        # before SetWindowPos can carry that cut into the desktop.
        held = self.dock.lift == peek.LIFT
        self.dock = None
        self.cues = director.Director()
        self.notices.started = None
        self.motion = motion.Motion(self.art)
        if self.interaction_pending:
            # Continue an existing question without replaying its entrance.
            asked = now - motion.NOTICE_HOLD / motion.NOTICE_FPS
            if held:
                self.motion.sample("magic", asked - motion.CAST_FRAMES / motion.CAST_FPS)
            self.motion.sample("pending", asked, self.options["reduced"])
        if self.animation_timer is not None:
            self.root.after_cancel(self.animation_timer)
        self.animate()

    def move_pet(self, x, y):
        if self.surface and self.surface.move(x, y):
            self.follow_pet()

    def follow_pet(self):
        if self.tooltip is not None:
            self.position_quota()

    def recover_position(self):
        if not self.surface:
            return
        with layer.physical_coordinates():
            placement = self.surface.placement()
            if not placement:
                return
            rect, work = placement
            width, height = rect.right - rect.left, rect.bottom - rect.top
            target = self.dock.x(work, width) if self.dock else rect.left
            x, y = monitors.clamp(work, target, rect.top, width, height)
            if (x, y) != (rect.left, rect.top):
                self.surface.move(x, y)
                # A scaled Tk window can round an exact edge move back outside.
                actual = self.surface.placement()
                if actual:
                    after, area = actual
                    dx = int(after.left < area.left) - int(after.right > area.right)
                    dy = int(after.top < area.top) - int(after.bottom > area.bottom)
                    if (dx < 0 and not dy and self.dock and self.dock.side == "right"
                            and self.surface.fit_right_edge(after, area.right)):
                        dx = 0
                    retry = monitors.clamp(area, x + dx, y + dy, width, height)
                    if retry != (x, y):
                        self.surface.move(*retry)
        # Tk overlays use the original thread DPI context.
        self.follow_pet()

    def end_drag(self, event):
        if self.dragging and self.drag_moved:
            placement = self.surface.placement() if self.surface else None
            if placement and not self.dock:
                side = peek.drop_side(*placement)
                if side:
                    self.dock = peek.Dock(side)
                    self.notices.started = None
                    if self.animation != "working" and not self.interaction_pending:
                        self.cues.crossing(side, True, time.monotonic())
                    else:
                        self.cues.cross = self.cues.result = None
            self.recover_position()
        point = None
        if (self.dragging and not self.dock and not self.drag_moved and not self.drag_threshold_crossed(event)
                and event.widget is self.canvas and not self.interaction_pending
                and not self.options["reduced"] and self.surface and self.surface.last):
            cursor = self.surface.cursor_in_sprite()
            if sprites.hit_sprite(self.surface.last[0],cursor):
                point = cursor
        now = time.monotonic()
        # Let the existing click path drain pending requests before reacting.
        super().end_drag(event)
        if point and not self.interaction_pending and self.animation != "working":
            self.motion.poke(now,point[0]-motion.EYE_CENTER[0],now-self.press_at)

    def next_screen(self):
        if self.surface:
            self.surface.set_lift(0)
        displays = monitors.screens()
        placement = self.surface.placement() if self.surface else None
        if len(displays) < 2 or not placement:
            return
        rect, work = placement
        current = monitors.for_window(self.surface.hwnd).device
        index = next((i for i, d in enumerate(displays) if d.device == current), -1)
        target = displays[(index + 1) % len(displays)].work
        x = (self.dock.x(target, rect.right-rect.left) if self.dock else
             target.left + rect.left - work.left)
        self.move_pet(*monitors.clamp(target, x,
                                      target.top + rect.top - work.top,
                                      rect.right - rect.left, rect.bottom - rect.top))

    def hover_enter(self, event=None):
        if self.hidden:
            return
        self.rest_since = time.monotonic()
        self.interrupt_roam(self.rest_since)
        super().hover_enter(event)

    def set_visibility(self, visible):
        try:
            prefs.save(pet_visible=visible)
        except OSError:
            messagebox.showerror("Quota Pulse", "Unable to save settings" if self.options["language"] == "en"
                                 else "设置保存失败")
        self.read_at = 0

    def sync_visibility(self, now):
        if self.dragging:
            return
        hide = not self.options.get("pet_visible", True)
        if hide == self.hidden:
            return
        self.hidden = hide
        self.interrupt_roam(now)
        self.rest_since = now
        if hide:
            if self.shortcuts is not None and self.shortcuts.winfo_exists():
                self.shortcuts.dismiss()
            self.hide_quota()
            if self.surface:
                self.surface.set_lift(0)
            self.root.withdraw()
        else:
            self.root.deiconify()
            self.recover_position()

    def toggle_focus(self):
        try:
            prefs.save(focus=not prefs.read()["focus"])
        except OSError:
            messagebox.showerror("Quota Pulse", "Unable to save settings" if self.options["language"] == "en"
                                 else "设置保存失败")
        self.read_at = 0

    def toggle_empty(self, active):
        self.empty.observe(self.latest_quota, time.time())
        if self.empty.toggle(active, time.time()):
            self.rest_since = time.monotonic()
            self.interrupt_roam(self.rest_since)

    def empty_command(self, language):
        if self.empty_menu:
            self.menu.delete(3)
            self.empty_menu = False
        active = self.empty.active
        if not active:
            return
        if self.empty.waiting:
            label = "Resume normal companion for now" if language == "en" else "本次恢复普通桌宠"
        else:
            label = "Wait for quota to reset" if language == "en" else "继续等额度恢复"
        self.menu.insert_command(3, label=label, command=lambda: self.toggle_empty(active))
        self.empty_menu = True

    def reminder_commands(self, language):
        if self.ignore_index is not None:
            self.menu.delete(self.ignore_index)
            self.ignore_index = None
        self.empty_command(language)
        self.drain_interactions()
        target = self.interaction_details and self.interaction_details.dismissible()
        if target is not None:
            self.ignore_index = 4 if self.empty_menu else 3
            label = "Dismiss this reminder" if language=="en" else "忽略本次提醒"
            self.menu.insert_command(self.ignore_index, label=label,
                                     command=lambda: self.ignore_question(target))

    def menu_visible(self):
        return ((self.shortcuts is not None and self.shortcuts.winfo_exists())
                or self.menu.winfo_ismapped())

    def show_menu(self, event):
        self.rest_since = time.monotonic()
        self.interrupt_roam(self.rest_since)
        options = prefs.read()
        language = options["language"]
        if options["focus"]:
            label = "Exit focus mode" if language == "en" else "退出专注模式"
        else:
            label = "Focus mode" if language == "en" else "进入专注模式"
        self.menu.entryconfigure(0, label=label)
        self.menu.entryconfigure(1, label="Move to next display" if language == "en" else "移到下一台显示器",
                                 state="normal" if len(monitors.screens()) > 1 else "disabled")
        self.reminder_commands(language)
        self.menu.entryconfigure(2, label="Hide companion" if language=="en" else "隐藏桌宠")
        self.menu.entryconfigure("end", label="Exit Quota Pulse" if language == "en" else "退出 Quota Pulse")
        if self.shortcuts is not None and self.shortcuts.winfo_exists():
            self.shortcuts.dismiss()
        self.hide_quota()
        if not pearl.high_contrast():
            try:
                self.shortcuts = pearl.Shortcuts(self.root, self.menu, options,
                    (self.published_quota or {}).get("logo", "normal"), ignore_index=self.ignore_index)
                self.shortcuts.post(event.x_root, event.y_root)
                return
            except (TclError, OSError):
                if self.shortcuts is not None and self.shortcuts.winfo_exists():
                    self.shortcuts.dismiss()
        super().show_menu(event)

    def interrupt_roam(self, now):
        self.excursion = None
        self.roam_after = now + 45

    def paint_dock(self, now, blocked):
        dock = self.dock
        if dock.previous is None:
            # Discard the pre-dock flight or alert. A later pull must not
            # resume an old turn, landing, or pending exit.
            self.motion = motion.Motion(self.art)
        frames = sprites.peek_frames(dock.side)
        point = self.surface.cursor_in_sprite()
        current = self.surface.last[0] if self.surface.edge == dock.side and self.surface.last else frames[0]
        # A stationary pointer may be overtaken by the moving silhouette.
        # Don't oscillate between A and B until it actually moves away.
        over = point is not None and (point == dock.hover_point or sprites.hit_sprite(current, point))
        dock.hover_point = point if over else None
        active = over or self.dragging or self.menu_visible()
        pixels, interval = self.cues.docked(
            dock, now, active, self.animation == "working", self.interaction_pending,
            self.options["reduced"], self.notices, blocked, time.time(),
            rest=self.empty)
        self.surface.paint(pixels, self.options["focus"], self.options["theme"], dock.side)
        delay = max(5, round(1000*(now+interval-time.monotonic())))
        self.animation_timer = self.root.after(delay, self.animate)

    def roam(self, now):
        """Take a short horizontal excursion, safely inside this monitor's work area."""
        if self.excursion is None and now < self.roam_after:
            return "idle", 0.
        placement = self.surface.placement() if self.surface is not None else None
        if placement is None:
            self.interrupt_roam(now)
            return "idle", 0.
        rect, work = placement
        width = rect.right - rect.left
        if not (work.left <= rect.left < rect.right <= work.right and
                work.top <= rect.top < rect.bottom <= work.bottom):
            self.interrupt_roam(now)
            return "idle", 0.
        if self.excursion is None:
            distance = random.randint(45, 100)
            targets = [rect.left + sign * distance for sign in (-1, 1)
                       if work.left <= rect.left + sign * distance <= work.right - width]
            if not targets:
                self.interrupt_roam(now)
                return "idle", 0.
            target = random.choice(targets)
            self.excursion = now, rect.left, target, distance / 48
        start, origin, target, duration = self.excursion
        phase = min(1., (now - start) / duration)
        position = round(origin + (target-origin)*phase**2*(3-2*phase))
        px, py = self.root.winfo_pointerxy()
        if (work.left <= position <= work.right - width and
                not (position-12 <= px <= position+width+12 and rect.top-12 <= py <= rect.bottom+12) and
                self.surface.move(position, rect.top)):
            if phase < 1.:
                velocity = 6*phase*(1-phase)*(target-origin)/duration
                return ("right" if target > origin else "left"), velocity
        self.interrupt_roam(now)
        return "idle", 0.

    def animate(self):
        now = time.monotonic()
        if now >= self.read_at:
            previous = self.options
            tuning = art.updated(self.art)
            if tuning != self.art:
                self.art = self.motion.config = tuning
            self.options = prefs.read()
            self.read_at = now + 2
            if not self.hidden and not self.dragging and not self.cues.lift:
                self.recover_position()
            if any(previous[key] != self.options[key] for key in ("theme", "language")):
                self.update_status(self.snapshot)
                if self.tooltip is not None:
                    self.hide_quota()
                    self.hover_enter()
            elif self.tooltip is not None:
                # The marker can move without a change in the quota text.
                if self.tooltip.card.update(self.hover_rows()):
                    self.position_quota()
            if self.options["focus"] and self.root.winfo_containing(*self.root.winfo_pointerxy()) is self.caption:
                self.hide_quota()
        self.sync_visibility(now)
        if self.hidden:
            self.animation_timer = self.root.after(350,self.animate)
            return
        interacting = (self.dragging or self.hover_timer is not None or self.tooltip is not None
                       or self.menu_visible())
        waiting = bool(self.empty and (self.empty.waiting or self.empty.automatic))
        offline_pet = self.snapshot.state == "unknown" and self.empty and self.empty.dismissed
        attending = (self.interaction_pending or interacting or bool(self.dock) or waiting
                     or (self.snapshot.state != "idle" and not offline_pet))
        # A pending request remains clickable. A press alone must not end
        # the warning before the click is routed to request_attention().
        blocked = self.options["quiet"] or interacting or waiting
        if self.interaction_pending:
            blocked = (self.options["quiet"] or self.menu_visible()
                       or (self.dragging and self.drag_moved))
        if attending:
            self.rest_since = now
        if self.surface is None:
            self.surface = layer.Surface(self.root, self.caption)
        reduced = self.options["reduced"]
        working = self.animation == "working"
        # Only track running tasks here. Low quota belongs to the hover card.
        self.surface.eye.sample(self.snapshot.state == "working" and not self.interaction_pending,
                                now, reduced)
        travel = self.cues.cross
        pixels = self.cues.travel(now, reduced, self.interaction_pending)
        if pixels is not None:
            if self.empty:
                self.empty.interrupt()
            self.surface.paint(pixels, self.options["focus"], self.options["theme"], travel[0])
            self.animation_timer = self.root.after(max(5, round(1000*(now+1/30-time.monotonic()))), self.animate)
            return
        if self.dock:
            self.interrupt_roam(now)
            self.paint_dock(now, blocked)
            return
        if travel and not reduced and not self.interaction_pending:
            # Start a landing from the outgoing profile on a quick mouse-up.
            self.motion.sample("right" if travel[0] == "left" else "left", now)
        pending = self.interaction_pending
        deferred = self.cues.defer_question(now, self.notices, pending, blocked, reduced)
        if deferred:
            # The monitor changes animation to idle when a request arrives.
            # Keep the actual pose that was underneath this particular cue.
            pending = False
            working = self.motion.last_pose is not None and self.motion.last_pose.action == "magic"
        pixels = self.cues.standing(now, working, pending, reduced, self.dragging,
                                    pose=self.motion.last_pose)
        self.surface.set_lift(self.cues.lift)
        if self.cues.reset_body:
            self.cues.reset_body = False
            self.motion = motion.Motion(self.art)
            self.motion.sample("idle", now)
            self.motion.early_bubble = self.cues.landing_prompt
            self.cues.landing_prompt = None
        if pixels is not None:
            if self.empty:
                self.empty.interrupt()
            self.interrupt_roam(now)
            self.rest_since = now
            self.notices.started = None
            if self.cues.landing_prompt is not None:
                pixels = self.painter.prompt_over_landing(pixels, now-self.cues.landing_prompt)
            self.surface.paint(pixels, self.options["focus"], self.options["theme"])
            self.animation_timer = self.root.after(max(5, round(1000*(now+1/30-time.monotonic()))), self.animate)
            return
        sleep_in = (60*max(1,self.options["idle_minutes"])-(now-self.rest_since)
                    if self.options["sleep"] and not waiting else None)
        action = motion.requested_state(
            "pending" if pending else None,
            "magic" if working or self.cues.result else None,
            self.direction if self.dragging and self.drag_moved else None,
            "sleep" if sleep_in is not None and sleep_in <= 0 else None,
            "idle",
        )
        moving = now-self.pointer_at < POINTER_TIMEOUT
        velocity = self.velocity if moving else 0.
        # Don't start an optional 100 px excursion that would run into
        # bedtime. An excursion already in progress can finish normally.
        reserve = motion.BEDTIME_SECONDS+100/48+self.motion.config.landing_ms/1000
        bedtime = sleep_in is not None and sleep_in <= reserve and self.excursion is None
        if attending or action != "idle" or reduced or not self.options["roam"] or bedtime:
            self.interrupt_roam(now)
        else:
            action, velocity = self.roam(now)
        vertical = self.vertical if self.dragging and self.drag_moved and moving else 0.
        pointer = (self.last_x,self.last_y) if self.dragging and self.drag_moved else None
        cursor = None
        if (action=="idle" and not waiting and not deferred and not reduced and not self.dragging and not self.menu_visible()
                and (sleep_in is None or sleep_in>motion.BEDTIME_SECONDS)):
            point = self.surface.cursor_in_sprite()
            if point is not None:
                cursor = point[0]-motion.EYE_CENTER[0],point[1]-motion.EYE_CENTER[1]
        pose = self.motion.sample(action,now,reduced,velocity,vertical=vertical,pointer=pointer,
                                  sleep_in=sleep_in,cursor=cursor,
                                  quota_visible=self.tooltip is not None and not self.dragging and not waiting)
        # During the pause, don't start a second reminder ahead of the request.
        if self.interaction_pending and self.notices.started is None:
            blocked = True
        returning = self.empty and self.empty.exit is not None
        display = self.empty.sample(pose, now, reduced) if self.empty else pose
        if returning and self.empty.start is None and pose.action == "idle" and pose.source is None:
            # Rejoin the neutral phase instead of an arbitrary point on the
            # idle tail clock that ran behind the waiting pose.
            self.motion = motion.Motion(self.art)
            display = pose = self.motion.sample("idle", now, reduced)
        pixels = self.notices.paint(display, self.painter.frame(display), time.time(), now, reduced, blocked or pending)
        self.surface.paint(pixels, self.options["focus"], self.options["theme"])
        delay = self.motion.next_delay(pose,time.monotonic(),reduced)
        if display is not pose and not reduced:
            delay = 33 if self.empty.exit is not None or now-self.empty.start < 1.6 else 60
        if self.notices.started is not None or deferred:
            interval = .1 if reduced else 1/30
            delay = min(delay, max(5, round(1000*(now+interval-time.monotonic()))))
        self.animation_timer = self.root.after(delay, self.animate)


if __name__ == "__main__":
    pearl.set_app_id()
    base.main(Dragon)
