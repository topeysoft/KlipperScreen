import logging

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib, Pango
from ks_includes.screen_panel import ScreenPanel


class Panel(ScreenPanel):
    def __init__(self, screen, title):
        title = title or "ACE Pro"
        super().__init__(screen, title)

        self.selected_slot = 0
        self.feed_assist_active = False
        self.dryer_temps = ['35', '40', '45', '50', '55', '60', '65', '70']
        self.dryer_temp = 50
        self.dryer_duration = 120  # minutes

        # Default ACE data
        self.ace_data = {
            'status': 'unknown',
            'temp': 0,
            'dryer_status': {
                'status': 'stop',
                'target_temp': 0,
                'duration': 0,
                'remain_time': 0
            },
            'gate_color': ['FFFFFF', 'FFFFFF', 'FFFFFF', 'FFFFFF'],
            'gate_material': ['', '', '', ''],
            'gate_temp': [0, 0, 0, 0],
            'active_gate': ['empty', 'empty', 'empty', 'empty'],
            'spool_id': [0, 0, 0, 0],
            'selected_gate': -1,
            'endless_spool': False,
            'extruder_sensor': False,
            'toolhead_sensor': False
        }

        # Load current ACE data
        ace = self._printer.get_stat("ace")
        if ace:
            self.ace_data.update(ace)
            # Initialize feed assist state from actual status
            if 'feed_assist_index' in ace and ace['feed_assist_index'] != -1:
                self.feed_assist_active = True

        self.labels = {}
        self.slot_widgets = {}

        # Track which slot is showing action options (-1 = none)
        self.slot_action_mode = -1

        # Create main layout
        self.main_grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=False, row_spacing=5)

        # Track current slot page for multi-device support
        self.slot_page = 0

        # Create filament slots (supports dynamic gate count with pagination)
        self.labels['slots_panel_container'] = self.create_slots_panel()
        self.main_grid.attach(self.labels['slots_panel_container'], 0, 0, 4, 1)

        # Create filament path visualization
        self.main_grid.attach(self.create_status_panel(), 0, 1, 4, 1)

        # Create info bar (temp, time, feed assist, endless spool)
        self.main_grid.attach(self.create_info_bar(), 0, 2, 4, 1)

        # Create control buttons
        self.main_grid.attach(self.create_controls_panel(), 0, 3, 4, 1)

        # Menu system
        self.menu = ['ace_menu']
        self.labels['ace_menu'] = self.main_grid

        # Create sub-menus
        self.labels['dryer_menu'] = self.create_dryer_panel()
        self.labels['advanced_menu'] = self.create_advanced_panel()
        self.labels['gate_config_menu'] = self.create_gate_config_panel()
        self.labels['device_scanner_menu'] = self.create_device_scanner_panel()
        self.labels['device_list_menu'] = self.create_device_list_panel()

        # Track which gate is being configured
        self.selected_config_gate = 0

        # Store scan results
        self.scan_results = None

        self.content.add(self.labels['ace_menu'])

    def create_status_panel(self):
        """Create the status panel with filament path visualization"""
        panel = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        panel.get_style_context().add_class("frame-item")
        panel.set_margin_start(5)
        panel.set_margin_end(5)

        # Filament path visualization (full width)
        self.labels['path_visualization'] = Gtk.DrawingArea()
        self.labels['path_visualization'].set_size_request(-1, 60)
        self.labels['path_visualization'].connect("draw", self.draw_filament_path)

        panel.pack_start(self.labels['path_visualization'], True, True, 5)

        return panel

    def create_info_bar(self):
        """Create info bar with temp, time, feed assist, and endless spool toggle"""
        info_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        info_bar.set_margin_start(5)
        info_bar.set_margin_end(5)

        # Left: Dryer status, Temp and Time
        temp_time_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)

        # Dryer status
        self.labels['dryer_status_label'] = Gtk.Label(halign=Gtk.Align.START)
        self.update_dryer_status_inline()
        temp_time_box.pack_start(self.labels['dryer_status_label'], False, False, 0)

        # Temperature
        temp_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        temp_icon = self._gtk.Image("heat-up", self._gtk.img_scale * 0.6)
        self.labels['temp_display'] = Gtk.Label(halign=Gtk.Align.START)
        self.update_temp_display()
        temp_box.pack_start(temp_icon, False, False, 0)
        temp_box.pack_start(self.labels['temp_display'], False, False, 0)

        # Time
        time_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        time_icon = self._gtk.Image("clock", self._gtk.img_scale * 0.6)
        self.labels['time_display'] = Gtk.Label(halign=Gtk.Align.START)
        self.update_time_display()
        time_box.pack_start(time_icon, False, False, 0)
        time_box.pack_start(self.labels['time_display'], False, False, 0)

        temp_time_box.pack_start(temp_box, False, False, 0)
        temp_time_box.pack_start(time_box, False, False, 0)

        # Center: Spacer
        spacer = Gtk.Box(hexpand=True)

        # Feed Assist toggle
        feed_assist_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        feed_assist_box.set_valign(Gtk.Align.CENTER)
        feed_assist_label = Gtk.Label(label="Feed Assist")
        feed_assist_label.get_style_context().add_class("ace-small-label")
        self.labels['feed_assist_switch'] = Gtk.Switch()
        self.labels['feed_assist_switch'].set_active(self.feed_assist_active)
        self.labels['feed_assist_switch'].connect("notify::active", self.toggle_feed_assist_switch)
        feed_assist_box.pack_start(feed_assist_label, False, False, 0)
        feed_assist_box.pack_start(self.labels['feed_assist_switch'], False, False, 0)

        # Endless spool toggle
        endless_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        endless_box.set_valign(Gtk.Align.CENTER)
        endless_label = Gtk.Label(label="Endless")
        endless_label.get_style_context().add_class("ace-small-label")
        self.labels['endless_spool'] = Gtk.Switch()
        self.labels['endless_spool'].set_active(self.ace_data.get('endless_spool', False))
        self.labels['endless_spool'].connect("notify::active", self.toggle_endless_spool)
        endless_box.pack_start(endless_label, False, False, 0)
        endless_box.pack_start(self.labels['endless_spool'], False, False, 0)

        info_bar.pack_start(temp_time_box, False, False, 5)
        info_bar.pack_start(spacer, True, True, 0)
        info_bar.pack_start(feed_assist_box, False, False, 10)
        info_bar.pack_start(endless_box, False, False, 5)

        return info_bar

    def toggle_feed_assist_switch(self, switch, gparam):
        """Toggle feed assist mode from switch"""
        if switch.get_active():
            # Enable feed assist for selected slot
            index = self.ace_data.get('selected_gate', 0)
            if index < 0:
                index = 0
            logging.info(f"Enabling feed assist for slot {index}")
            self._screen._ws.klippy.gcode_script(f"ACE_ENABLE_FEED_ASSIST INDEX={index}")
            self.feed_assist_active = True
        else:
            # Disable feed assist
            index = self.ace_data.get('selected_gate', 0)
            if index < 0:
                index = 0
            logging.info("Disabling feed assist")
            self._screen._ws.klippy.gcode_script(f"ACE_DISABLE_FEED_ASSIST INDEX={index}")
            self.feed_assist_active = False

    def create_gate_config_button(self, gate_index, material, color_hex):
        """Create a button that shows gate number, material/color and opens configuration panel"""
        btn = Gtk.Button()
        btn.connect("clicked", self.open_gate_config, gate_index)

        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)

        # Color swatch (small circle showing filament color)
        color_swatch = Gtk.DrawingArea()
        color_swatch.set_size_request(20, 20)
        color_swatch.connect("draw", self.draw_gate_color_swatch, color_hex)

        # Gate info (number + material)
        info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # Gate number
        gate_label = Gtk.Label()
        gate_label.set_markup(f"<small><b>T{gate_index}</b></small>")
        gate_label.set_halign(Gtk.Align.START)

        # Material name
        material_label = Gtk.Label()
        material_label.set_markup(f"<small>{material}</small>")
        material_label.set_halign(Gtk.Align.START)
        material_label.set_max_width_chars(5)
        material_label.set_ellipsize(Pango.EllipsizeMode.END)

        info_box.pack_start(gate_label, False, False, 0)
        info_box.pack_start(material_label, False, False, 0)

        btn_box.pack_start(color_swatch, False, False, 2)
        btn_box.pack_start(info_box, True, True, 0)

        btn.add(btn_box)
        btn.get_style_context().add_class("ace-gate-btn")
        btn.set_tooltip_text(f"Configure Gate {gate_index}")

        return btn

    def draw_gate_color_swatch(self, widget, cr, color_hex):
        """Draw a small color circle for gate config button"""
        import math

        try:
            if len(color_hex) == 6:
                r = int(color_hex[0:2], 16) / 255.0
                g = int(color_hex[2:4], 16) / 255.0
                b = int(color_hex[4:6], 16) / 255.0
            else:
                r = g = b = 0.5
        except (ValueError, IndexError):
            r = g = b = 0.5

        width = widget.get_allocated_width()
        height = widget.get_allocated_height()
        radius = min(width, height) / 2 - 1

        # Draw filled circle with color
        cr.set_source_rgb(r, g, b)
        cr.arc(width / 2, height / 2, radius, 0, 2 * math.pi)
        cr.fill()

        # White border
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(1)
        cr.arc(width / 2, height / 2, radius, 0, 2 * math.pi)
        cr.stroke()

        return False

    def draw_gate_color_bar(self, widget, cr, color_hex):
        """Draw a color indicator bar for gate config button"""
        try:
            if len(color_hex) == 6:
                r = int(color_hex[0:2], 16) / 255.0
                g = int(color_hex[2:4], 16) / 255.0
                b = int(color_hex[4:6], 16) / 255.0
            else:
                r = g = b = 0.5
        except (ValueError, IndexError):
            r = g = b = 0.5

        width = widget.get_allocated_width()
        height = widget.get_allocated_height()

        cr.set_source_rgb(r, g, b)
        cr.rectangle(0, 0, width, height)
        cr.fill()

        return False

    def open_gate_config(self, widget, gate_index):
        """Open gate configuration panel"""
        self.selected_config_gate = gate_index
        # Update header in config panel
        if 'config_gate_header' in self.labels:
            self.labels['config_gate_header'].set_markup(f"<big><b>Configure Gate {gate_index}</b></big>")
        # Pre-populate with current values
        if gate_index < len(self.ace_data['gate_material']):
            self.config_material = self.ace_data['gate_material'][gate_index] or "PLA"
            self.config_color = self.ace_data['gate_color'][gate_index] or "FFFFFF"
            self.config_temp = self.ace_data['gate_temp'][gate_index] if gate_index < len(self.ace_data['gate_temp']) else 230
        # Update visual selection indicators
        if hasattr(self, 'material_buttons'):
            for mat, btn in self.material_buttons.items():
                ctx = btn.get_style_context()
                if mat == self.config_material:
                    ctx.add_class("button_active")
                else:
                    ctx.remove_class("button_active")
        if hasattr(self, 'color_swatches'):
            for swatch in self.color_swatches.values():
                swatch.queue_draw()
        if hasattr(self, 'temp_buttons'):
            for temp, btn in self.temp_buttons.items():
                ctx = btn.get_style_context()
                if temp == self.config_temp:
                    ctx.add_class("button_active")
                else:
                    ctx.remove_class("button_active")
        # Update header indicators
        if 'config_indicator_material' in self.labels:
            self.labels['config_indicator_material'].set_markup(f"<b>{self.config_material}</b>")
        if 'config_indicator_color' in self.labels:
            self.labels['config_indicator_color'].queue_draw()
        if 'config_indicator_temp' in self.labels:
            self.labels['config_indicator_temp'].set_markup(f"<small>{self.config_temp}°C</small>")
        self.load_menu(widget, 'gate_config', f"Configure Gate {gate_index}")

    def update_dryer_status_inline(self):
        """Update the inline dryer status label"""
        dryer = self.ace_data.get('dryer_status', {})
        status = dryer.get('status', 'stop')

        if status == 'stop':
            text = "<b>Ready</b>"
            color_class = "ace-status-ready"
        elif status == 'drying':
            text = "<b>Drying</b>"
            color_class = "ace-status-busy"
        elif status == 'heating':
            text = "<b>Heating</b>"
            color_class = "ace-status-busy"
        else:
            text = f"<b>{status.capitalize()}</b>"
            color_class = "ace-status-busy"

        if 'dryer_status_label' in self.labels:
            self.labels['dryer_status_label'].set_markup(text)
            # Update style
            ctx = self.labels['dryer_status_label'].get_style_context()
            ctx.remove_class("ace-status-ready")
            ctx.remove_class("ace-status-busy")
            ctx.add_class(color_class)

    def update_temp_display(self):
        """Update temperature display"""
        dryer = self.ace_data.get('dryer_status', {})
        status = dryer.get('status', 'stop')
        current = self.ace_data.get('temp', 0)

        if status == 'stop':
            text = f"{current}°C"
        else:
            target = dryer.get('target_temp', 0)
            text = f"{current}°C/{target}°C"

        if 'temp_display' in self.labels:
            self.labels['temp_display'].set_markup(text)

    def update_time_display(self):
        """Update time/dryer remaining display"""
        dryer = self.ace_data.get('dryer_status', {})
        status = dryer.get('status', 'stop')

        if status == 'stop':
            text = "--:--:--"
        else:
            remain = dryer.get('remain_time', 0)  # remain_time is in seconds
            hours = int(remain // 3600)
            mins = int((remain % 3600) // 60)
            secs = int(remain % 60)
            text = f"{hours:02d}:{mins:02d}:{secs:02d}"

        if 'time_display' in self.labels:
            self.labels['time_display'].set_markup(text)

    def draw_filament_path(self, widget, cr):
        """Draw the filament path visualization like img3: Gate spool → tube with progress → toolhead"""
        import math

        width = widget.get_allocated_width()
        height = widget.get_allocated_height()

        # Get selected gate info
        selected = self.ace_data.get('selected_gate', -1)

        # Get filament color for selected gate
        if selected >= 0 and selected < len(self.ace_data['gate_color']):
            color_hex = self.ace_data['gate_color'][selected]
            try:
                if len(color_hex) == 6:
                    fil_r = int(color_hex[0:2], 16) / 255.0
                    fil_g = int(color_hex[2:4], 16) / 255.0
                    fil_b = int(color_hex[4:6], 16) / 255.0
                else:
                    fil_r = fil_g = fil_b = 0.5
            except (ValueError, IndexError):
                fil_r = fil_g = fil_b = 0.5
        else:
            fil_r = fil_g = fil_b = 0.5

        # Colors
        inactive_color = (0.3, 0.3, 0.3)  # Dark gray for inactive tube
        filament_color = (fil_r, fil_g, fil_b)  # Selected filament color

        # Layout dimensions
        spool_x = width * 0.08
        spool_y = height * 0.5
        spool_radius = 35  # Same size as gate spool icons (70/2)

        tube_start_x = spool_x + spool_radius + 5
        tube_end_x = width * 0.95
        tube_y = height * 0.5
        tube_height = 12

        # Stage positions along the tube (as percentages)
        inlet_pct = 0.25
        outlet_pct = 0.60
        entry_sensor_pct = 0.85

        # Determine fill progress based on filament position
        fill_progress = 0.0
        if selected >= 0 and selected < len(self.ace_data['active_gate']):
            gate_status = self.ace_data['active_gate'][selected]
            extruder_active = self.ace_data.get('extruder_sensor', False)
            toolhead_active = self.ace_data.get('toolhead_sensor', False)

            if gate_status != 'empty':
                fill_progress = inlet_pct  # At gate/inlet
                if extruder_active:
                    fill_progress = entry_sensor_pct  # At extruder/entry sensor
                if toolhead_active:
                    fill_progress = 1.0  # At toolhead

        # Draw the tube background (inactive)
        tube_width = tube_end_x - tube_start_x
        cr.set_source_rgb(*inactive_color)
        cr.rectangle(tube_start_x, tube_y - tube_height/2, tube_width, tube_height)
        cr.fill()

        # Draw the filament fill (progress)
        if fill_progress > 0:
            fill_width = tube_width * fill_progress
            cr.set_source_rgb(*filament_color)
            cr.rectangle(tube_start_x, tube_y - tube_height/2, fill_width, tube_height)
            cr.fill()

        # Draw tube border
        cr.set_source_rgb(0.6, 0.6, 0.6)
        cr.set_line_width(1)
        cr.rectangle(tube_start_x, tube_y - tube_height/2, tube_width, tube_height)
        cr.stroke()

        # Draw the spool icon (selected gate)
        # Outer circle with filament color
        cr.set_source_rgb(*filament_color)
        cr.arc(spool_x, spool_y, spool_radius, 0, 2 * math.pi)
        cr.fill()

        # Inner circle (hole)
        cr.set_source_rgb(0.1, 0.1, 0.1)
        cr.arc(spool_x, spool_y, spool_radius * 0.45, 0, 2 * math.pi)
        cr.fill()

        # White borders
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(1.5)
        cr.arc(spool_x, spool_y, spool_radius, 0, 2 * math.pi)
        cr.stroke()
        cr.arc(spool_x, spool_y, spool_radius * 0.45, 0, 2 * math.pi)
        cr.stroke()

        # Gate number inside spool (centered both horizontally and vertically)
        cr.set_source_rgb(1, 1, 1)
        cr.select_font_face("Sans", 0, 1)  # Bold
        cr.set_font_size(18)
        if selected >= 0:
            gate_text = str(selected)
        else:
            gate_text = "?"
        text_extents = cr.text_extents(gate_text)
        # Center horizontally: x - width/2
        # Center vertically: y + height/2 (cairo text baseline is at bottom)
        text_x = spool_x - text_extents.width / 2 - text_extents.x_bearing
        text_y = spool_y + text_extents.height / 2
        cr.move_to(text_x, text_y)
        cr.show_text(gate_text)

        # Draw toolhead icon at end
        nozzle_x = tube_end_x + 8
        nozzle_y = tube_y
        cr.set_source_rgb(0.7, 0.7, 0.7)
        # Simple nozzle shape
        cr.move_to(nozzle_x, nozzle_y - 6)
        cr.line_to(nozzle_x + 8, nozzle_y - 6)
        cr.line_to(nozzle_x + 6, nozzle_y + 6)
        cr.line_to(nozzle_x + 2, nozzle_y + 6)
        cr.close_path()
        cr.fill()

        # Draw stage labels with arrows
        cr.set_source_rgb(0.7, 0.7, 0.7)
        cr.select_font_face("Sans", 0, 0)
        cr.set_font_size(8)

        # Gate label (below spool)
        gate_label = "Gate"
        text_extents = cr.text_extents(gate_label)
        cr.move_to(spool_x - text_extents.width / 2, spool_y + spool_radius + 12)
        cr.show_text(gate_label)

        # Inlet label (above tube)
        inlet_x = tube_start_x + tube_width * inlet_pct
        inlet_label = "Inlet"
        text_extents = cr.text_extents(inlet_label)
        cr.move_to(inlet_x - text_extents.width / 2, tube_y - tube_height/2 - 8)
        cr.show_text(inlet_label)
        # Arrow
        cr.move_to(inlet_x, tube_y - tube_height/2 - 3)
        cr.line_to(inlet_x - 3, tube_y - tube_height/2 - 6)
        cr.line_to(inlet_x + 3, tube_y - tube_height/2 - 6)
        cr.close_path()
        cr.fill()

        # Outlet label
        outlet_x = tube_start_x + tube_width * outlet_pct
        outlet_label = "Outlet"
        text_extents = cr.text_extents(outlet_label)
        cr.move_to(outlet_x - text_extents.width / 2, tube_y - tube_height/2 - 8)
        cr.show_text(outlet_label)
        # Arrow
        cr.move_to(outlet_x, tube_y - tube_height/2 - 3)
        cr.line_to(outlet_x - 3, tube_y - tube_height/2 - 6)
        cr.line_to(outlet_x + 3, tube_y - tube_height/2 - 6)
        cr.close_path()
        cr.fill()

        # Entry Sensor label
        sensor_x = tube_start_x + tube_width * entry_sensor_pct
        sensor_label = "Entry Sensor"
        text_extents = cr.text_extents(sensor_label)
        cr.move_to(sensor_x - text_extents.width / 2, tube_y - tube_height/2 - 8)
        cr.show_text(sensor_label)
        # Arrow
        cr.move_to(sensor_x, tube_y - tube_height/2 - 3)
        cr.line_to(sensor_x - 3, tube_y - tube_height/2 - 6)
        cr.line_to(sensor_x + 3, tube_y - tube_height/2 - 6)
        cr.close_path()
        cr.fill()

        return False

    def create_slots_panel(self):
        """Create filament slot display - supports 4+ gates with pagination"""
        num_gates = self.ace_data.get('num_gates', 4)

        # Container for slots and pagination
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)

        # Create slots box
        slots_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, homogeneous=True, spacing=5)
        slots_box.set_margin_start(5)
        slots_box.set_margin_end(5)

        if num_gates <= 4:
            # Simple 1x4 horizontal layout
            for i in range(num_gates):
                slot_widget = self.create_slot_widget(i)
                slots_box.pack_start(slot_widget, True, True, 0)
        else:
            # Paginated view for >4 gates
            # Show 4 gates at a time
            if not hasattr(self, 'slot_page'):
                self.slot_page = 0

            start_gate = self.slot_page * 4
            end_gate = min(start_gate + 4, num_gates)

            for i in range(start_gate, end_gate):
                slot_widget = self.create_slot_widget(i)
                slots_box.pack_start(slot_widget, True, True, 0)

            # Add pagination controls if needed
            if num_gates > 4:
                nav_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
                nav_box.set_halign(Gtk.Align.CENTER)

                prev_btn = self._gtk.Button("arrow-left", "", "color1")
                prev_btn.connect("clicked", self.prev_slot_page)
                prev_btn.set_sensitive(self.slot_page > 0)

                page_label = Gtk.Label()
                total_pages = (num_gates + 3) // 4
                page_label.set_markup(f"<b>Page {self.slot_page + 1}/{total_pages}</b>")
                page_label.set_margin_start(10)
                page_label.set_margin_end(10)
                self.labels['slot_page_label'] = page_label

                next_btn = self._gtk.Button("arrow-right", "", "color1")
                next_btn.connect("clicked", self.next_slot_page)
                next_btn.set_sensitive(self.slot_page < total_pages - 1)

                nav_box.pack_start(prev_btn, False, False, 0)
                nav_box.pack_start(page_label, False, False, 0)
                nav_box.pack_start(next_btn, False, False, 0)

                container.pack_start(nav_box, False, False, 5)

        container.pack_start(slots_box, True, True, 0)
        return container

    def prev_slot_page(self, widget):
        """Go to previous page of slots"""
        if hasattr(self, 'slot_page') and self.slot_page > 0:
            self.slot_page -= 1
            self.rebuild_slots_panel()

    def next_slot_page(self, widget):
        """Go to next page of slots"""
        num_gates = self.ace_data.get('num_gates', 4)
        total_pages = (num_gates + 3) // 4
        if hasattr(self, 'slot_page') and self.slot_page < total_pages - 1:
            self.slot_page += 1
            self.rebuild_slots_panel()

    def rebuild_slots_panel(self):
        """Rebuild the slots panel after page change or gate count update"""
        # Remove old panel
        for child in self.main_grid.get_children():
            if child == self.labels.get('slots_panel_container'):
                self.main_grid.remove(child)

        # Create new panel
        self.labels['slots_panel_container'] = self.create_slots_panel()
        self.main_grid.attach(self.labels['slots_panel_container'], 0, 0, 4, 1)
        self.main_grid.show_all()

    def create_slot_widget(self, index):
        """Create a slot widget with normal view and action overlay"""
        # Use EventBox to make entire slot clickable
        event_box = Gtk.EventBox()
        event_box.connect("button-press-event", self.on_slot_clicked, index)
        event_box.set_above_child(False)
        self.slot_widgets[f'eventbox_{index}'] = event_box

        slot_frame = Gtk.Frame()
        slot_frame.get_style_context().add_class("frame-item")
        slot_frame.get_style_context().add_class("ace-slot-frame")

        # Add status-based styling
        status = self.ace_data['active_gate'][index]
        if status == 'empty':
            slot_frame.get_style_context().add_class("ace-slot-empty")
        elif status == 'ready':
            slot_frame.get_style_context().add_class("ace-slot-ready")

        if self.ace_data['selected_gate'] == index:
            slot_frame.get_style_context().add_class("ace-slot-selected")

        # Use Stack to switch between normal and action views
        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        stack.set_transition_duration(150)

        # Normal view: spool icon -> material name -> color underline
        normal_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        normal_box.set_margin_start(5)
        normal_box.set_margin_end(5)
        normal_box.set_margin_top(8)
        normal_box.set_margin_bottom(5)
        normal_box.set_halign(Gtk.Align.CENTER)

        # Status label above spool
        status = self.ace_data['active_gate'][index]
        status_label = Gtk.Label()
        status_label.set_markup(f"<small>{status.capitalize()}</small>")
        status_label.get_style_context().add_class(f"ace-gate-status-{status}")
        self.slot_widgets[f'status_{index}'] = status_label

        # Spool icon with slot number inside
        spool_area = Gtk.DrawingArea()
        spool_area.set_size_request(70, 70)
        spool_area.connect("draw", self.draw_spool_with_number, index)
        self.slot_widgets[f'color_{index}'] = spool_area

        # Material name and temp below spool
        material = self.ace_data['gate_material'][index] or "Empty"
        temp = self.ace_data['gate_temp'][index] if index < len(self.ace_data['gate_temp']) else 230
        material_label = Gtk.Label()
        material_label.set_markup(f"<b>{material}</b> • <small>{temp}°C</small>")
        material_label.set_max_width_chars(12)
        material_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.slot_widgets[f'material_{index}'] = material_label

        # Color underline indicator
        color_bar = Gtk.DrawingArea()
        color_bar.set_size_request(60, 4)
        color_bar.connect("draw", self.draw_slot_color_bar, index)
        self.slot_widgets[f'colorbar_{index}'] = color_bar

        normal_box.pack_start(status_label, False, False, 0)
        normal_box.pack_start(spool_area, False, False, 0)
        normal_box.pack_start(material_label, False, False, 0)
        normal_box.pack_start(color_bar, False, False, 0)

        # Action view: Select and Edit buttons
        action_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        action_box.set_margin_start(3)
        action_box.set_margin_end(3)
        action_box.set_margin_top(5)
        action_box.set_margin_bottom(5)
        action_box.set_valign(Gtk.Align.CENTER)

        # Gate label at top
        action_label = Gtk.Label()
        action_label.set_markup(f"<b>T{index}</b>")

        # Select button
        select_btn = Gtk.Button(label="Select")
        select_btn.connect("clicked", self.action_select_slot, index)
        select_btn.get_style_context().add_class("color3")

        # Edit button
        edit_btn = Gtk.Button(label="Edit")
        edit_btn.connect("clicked", self.action_edit_slot, index)
        edit_btn.get_style_context().add_class("color1")

        # Cancel button to go back
        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.connect("clicked", self.action_cancel_slot, index)

        action_box.pack_start(action_label, False, False, 0)
        action_box.pack_start(select_btn, False, False, 0)
        action_box.pack_start(edit_btn, False, False, 0)
        action_box.pack_start(cancel_btn, False, False, 0)

        # Add views to stack
        stack.add_named(normal_box, "normal")
        stack.add_named(action_box, "action")
        stack.set_visible_child_name("normal")

        self.slot_widgets[f'stack_{index}'] = stack

        slot_frame.add(stack)
        event_box.add(slot_frame)

        # Store reference to frame for styling
        self.slot_widgets[f'frame_{index}'] = slot_frame

        return event_box

    def on_slot_clicked(self, widget, event, index):
        """Handle slot click - toggle action mode"""
        # If action mode is active for this slot, ignore EventBox clicks
        # (let the buttons handle their own clicks)
        if self.slot_action_mode == index:
            return False
        else:
            # Show actions for this slot
            self.show_slot_actions(index)
        return True

    def show_slot_actions(self, index):
        """Show action buttons for a slot"""
        # Hide any currently shown actions
        if self.slot_action_mode >= 0:
            stack_key = f'stack_{self.slot_action_mode}'
            eventbox_key = f'eventbox_{self.slot_action_mode}'
            if stack_key in self.slot_widgets:
                self.slot_widgets[stack_key].set_visible_child_name("normal")
            if eventbox_key in self.slot_widgets:
                self.slot_widgets[eventbox_key].set_above_child(False)

        # Show actions for new slot
        stack_key = f'stack_{index}'
        eventbox_key = f'eventbox_{index}'
        if stack_key in self.slot_widgets:
            self.slot_widgets[stack_key].set_visible_child_name("action")
            self.slot_action_mode = index
        # Disconnect EventBox click handler so buttons receive clicks
        # set_above_child(False) allows clicks to pass through to child buttons
        if eventbox_key in self.slot_widgets:
            self.slot_widgets[eventbox_key].set_above_child(False)

    def hide_slot_actions(self):
        """Hide all slot action buttons"""
        if self.slot_action_mode >= 0:
            stack_key = f'stack_{self.slot_action_mode}'
            eventbox_key = f'eventbox_{self.slot_action_mode}'
            if stack_key in self.slot_widgets:
                self.slot_widgets[stack_key].set_visible_child_name("normal")
            if eventbox_key in self.slot_widgets:
                self.slot_widgets[eventbox_key].set_above_child(False)
        self.slot_action_mode = -1

    def action_select_slot(self, widget, index):
        """Select slot action - load this tool"""
        self.hide_slot_actions()
        logging.info(f"Selecting tool T{index}")
        self._screen._ws.klippy.gcode_script(f"T{index}")
        self.selected_slot = index
        # Update path visualization
        if 'path_visualization' in self.labels:
            self.labels['path_visualization'].queue_draw()

    def action_edit_slot(self, widget, index):
        """Edit slot action - open configuration panel"""
        self.hide_slot_actions()
        self.open_gate_config(widget, index)

    def action_cancel_slot(self, widget, index):
        """Cancel action - hide the action buttons"""
        self.hide_slot_actions()

    def draw_spool_with_number(self, widget, cr, index):
        """Draw a spool icon with the slot number inside"""
        import math

        # Get color for this slot
        try:
            color_hex = self.ace_data['gate_color'][index]
            if len(color_hex) == 6:
                r = int(color_hex[0:2], 16) / 255.0
                g = int(color_hex[2:4], 16) / 255.0
                b = int(color_hex[4:6], 16) / 255.0
            else:
                r = g = b = 0.5
        except (ValueError, IndexError, KeyError):
            r = g = b = 0.5

        width = widget.get_allocated_width()
        height = widget.get_allocated_height()
        center_x = width / 2
        center_y = height / 2
        outer_radius = min(width, height) / 2 - 2
        inner_radius = outer_radius * 0.45

        # Draw outer circle (spool) with filament color
        cr.set_source_rgb(r, g, b)
        cr.arc(center_x, center_y, outer_radius, 0, 2 * math.pi)
        cr.fill()

        # Draw inner circle (center hole) - darker background
        cr.set_source_rgb(0.1, 0.1, 0.1)
        cr.arc(center_x, center_y, inner_radius, 0, 2 * math.pi)
        cr.fill()

        # Draw white border on outer circle
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(2)
        cr.arc(center_x, center_y, outer_radius, 0, 2 * math.pi)
        cr.stroke()

        # Draw white border on inner circle
        cr.arc(center_x, center_y, inner_radius, 0, 2 * math.pi)
        cr.stroke()

        # Draw slot number in center (centered both horizontally and vertically)
        cr.set_source_rgb(1, 1, 1)
        cr.select_font_face("Sans", 0, 1)  # Bold
        cr.set_font_size(18)
        text = str(index + 1)  # 1-indexed display
        text_extents = cr.text_extents(text)
        text_x = center_x - text_extents.width / 2 - text_extents.x_bearing
        text_y = center_y + text_extents.height / 2
        cr.move_to(text_x, text_y)
        cr.show_text(text)

        return False

    def draw_slot_color_bar(self, widget, cr, index):
        """Draw a color indicator bar for a slot"""
        try:
            color_hex = self.ace_data['gate_color'][index]
            if len(color_hex) == 6:
                r = int(color_hex[0:2], 16) / 255.0
                g = int(color_hex[2:4], 16) / 255.0
                b = int(color_hex[4:6], 16) / 255.0
            else:
                r = g = b = 0.5
        except (ValueError, IndexError, KeyError):
            r = g = b = 0.5

        width = widget.get_allocated_width()
        height = widget.get_allocated_height()

        cr.set_source_rgb(r, g, b)
        cr.rectangle(0, 0, width, height)
        cr.fill()

        return False

    def create_controls_panel(self):
        """Create control buttons with icons"""
        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, homogeneous=True, spacing=5)
        controls.set_margin_start(5)
        controls.set_margin_end(5)

        # Pre-Load button (prepare filament at splitter)
        preload_btn = self._gtk.Button("load", _("Pre-Load"), "color3")
        preload_btn.connect("clicked", self.preload_selected)

        # Eject button (full retract)
        eject_btn = self._gtk.Button("retract", _("Eject"), "color2")
        eject_btn.connect("clicked", self.retract_current)

        # Stop button
        stop_btn = self._gtk.Button("stop", _("Stop"), "color2")
        stop_btn.connect("clicked", self.stop_ace)

        # Dryer button
        dryer_btn = self._gtk.Button("heat-up", _("Dryer"), "color4")
        dryer_btn.connect("clicked", self.load_menu, 'dryer', _("Dryer"))

        # More button (advanced controls)
        more_btn = self._gtk.Button("settings", _("More"), "color1")
        more_btn.connect("clicked", self.load_menu, 'advanced', _("Advanced"))

        controls.pack_start(preload_btn, True, True, 0)
        controls.pack_start(eject_btn, True, True, 0)
        controls.pack_start(stop_btn, True, True, 0)
        controls.pack_start(dryer_btn, True, True, 0)
        controls.pack_start(more_btn, True, True, 0)

        return controls

    def preload_selected(self, widget):
        """Pre-load filament to splitter for the selected slot"""
        if self.ace_data['selected_gate'] >= 0:
            index = self.ace_data['selected_gate']
            logging.info(f"Pre-loading tool T{index}")
            self._screen._ws.klippy.gcode_script(f"ACE_PRELOAD INDEX={index}")
        else:
            self._screen.show_popup_message(_("Tap a slot to select first"))

    def stop_ace(self, widget):
        """Stop all ACE operations"""
        logging.info("Stopping ACE operations")
        self._screen._ws.klippy.gcode_script("ACE_STOP")

    def load_selected(self, widget):
        """Load the currently selected slot"""
        if self.ace_data['selected_gate'] >= 0:
            index = self.ace_data['selected_gate']
            logging.info(f"Loading tool T{index}")
            self._screen._ws.klippy.gcode_script(f"T{index}")
        else:
            self._screen.show_popup_message(_("Tap a slot to select first"))

    def create_dryer_panel(self):
        """Create the dryer control panel"""
        dryer_grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=False, row_spacing=10, column_spacing=5)

        # Current status
        status_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        status_box.get_style_context().add_class("frame-item")

        self.labels['dryer_status_text'] = Gtk.Label(halign=Gtk.Align.START, hexpand=True)
        self.update_dryer_status_label()

        status_box.pack_start(self.labels['dryer_status_text'], True, True, 10)
        dryer_grid.attach(status_box, 0, 0, 4, 1)

        # Temperature selection
        temp_label = Gtk.Label(_("Temperature (°C)"))
        dryer_grid.attach(temp_label, 0, 1, 4, 1)

        temp_grid = Gtk.Grid(column_homogeneous=True)
        for j, temp in enumerate(self.dryer_temps):
            btn = self._gtk.Button(label=temp)
            btn.connect("clicked", self.set_dryer_temp, int(temp))
            ctx = btn.get_style_context()
            ctx.add_class("horizontal_togglebuttons")
            if int(temp) == self.dryer_temp:
                ctx.add_class("horizontal_togglebuttons_active")
            self.labels[f'dryer_temp_{temp}'] = btn
            temp_grid.attach(btn, j % 4, j // 4, 1, 1)

        dryer_grid.attach(temp_grid, 0, 2, 4, 1)

        # Duration selection
        duration_label = Gtk.Label(_("Duration (minutes)"))
        dryer_grid.attach(duration_label, 0, 3, 4, 1)

        duration_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 30, 480, 30)
        duration_scale.set_value(self.dryer_duration)
        duration_scale.set_digits(0)
        duration_scale.connect("value-changed", self.set_dryer_duration)
        self.labels['duration_scale'] = duration_scale
        dryer_grid.attach(duration_scale, 0, 4, 4, 1)

        # Control buttons
        start_btn = self._gtk.Button("heat-up", _("Start Drying"), "color3")
        start_btn.connect("clicked", self.start_drying)

        stop_btn = self._gtk.Button("cancel", _("Stop Drying"), "color2")
        stop_btn.connect("clicked", self.stop_drying)

        dryer_grid.attach(start_btn, 0, 5, 2, 1)
        dryer_grid.attach(stop_btn, 2, 5, 2, 1)

        return dryer_grid

    def create_advanced_panel(self):
        """Create the advanced controls panel"""
        advanced_grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=False, row_spacing=10, column_spacing=5)

        # Feed assist toggle at top
        feed_assist_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        feed_assist_box.get_style_context().add_class("frame-item")
        feed_assist_label = Gtk.Label(label="Feed Assist Mode", hexpand=True, halign=Gtk.Align.START)
        self.labels['feed_assist_btn'] = self._gtk.Button("arrow-down", "Enable", "color1")
        self.labels['feed_assist_btn'].connect("clicked", self.toggle_feed_assist)
        feed_assist_box.pack_start(feed_assist_label, True, True, 10)
        feed_assist_box.pack_start(self.labels['feed_assist_btn'], False, False, 10)
        advanced_grid.attach(feed_assist_box, 0, 0, 4, 1)

        # Feed controls
        feed_label = Gtk.Label()
        feed_label.set_markup("<b>Manual Feed/Retract</b>")
        advanced_grid.attach(feed_label, 0, 1, 4, 1)

        # Length input
        length_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        length_label = Gtk.Label(_("Length (mm):"))
        self.labels['length_entry'] = Gtk.SpinButton.new_with_range(10, 1000, 10)
        self.labels['length_entry'].set_value(100)
        length_box.pack_start(length_label, False, False, 5)
        length_box.pack_start(self.labels['length_entry'], True, True, 5)
        advanced_grid.attach(length_box, 0, 2, 2, 1)

        # Speed input
        speed_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        speed_label = Gtk.Label(_("Speed (mm/s):"))
        self.labels['speed_entry'] = Gtk.SpinButton.new_with_range(10, 100, 5)
        self.labels['speed_entry'].set_value(50)
        speed_box.pack_start(speed_label, False, False, 5)
        speed_box.pack_start(self.labels['speed_entry'], True, True, 5)
        advanced_grid.attach(speed_box, 2, 2, 2, 1)

        # Slot selector
        slot_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        slot_label = Gtk.Label(_("Slot:"))
        self.labels['slot_combo'] = Gtk.ComboBoxText()
        for i in range(4):
            self.labels['slot_combo'].append_text(f"T{i}")
        self.labels['slot_combo'].set_active(self.selected_slot)
        slot_box.pack_start(slot_label, False, False, 5)
        slot_box.pack_start(self.labels['slot_combo'], True, True, 5)
        advanced_grid.attach(slot_box, 0, 3, 2, 1)

        # Feed and retract buttons
        feed_btn = self._gtk.Button("arrow-down", _("Feed"), "color3")
        feed_btn.connect("clicked", self.manual_feed)

        retract_btn = self._gtk.Button("arrow-up", _("Retract"), "color2")
        retract_btn.connect("clicked", self.manual_retract)

        advanced_grid.attach(feed_btn, 0, 4, 2, 1)
        advanced_grid.attach(retract_btn, 2, 4, 2, 1)

        # Gate mapping section
        gate_label = Gtk.Label()
        gate_label.set_markup("<b>Gate Configuration</b>")
        advanced_grid.attach(gate_label, 0, 5, 4, 1)

        gate_map_btn = self._gtk.Button("settings", _("Configure Gates"), "color1")
        gate_map_btn.connect("clicked", self.show_gate_config)
        advanced_grid.attach(gate_map_btn, 0, 6, 4, 1)

        # Gate sync section
        sync_label = Gtk.Label()
        sync_label.set_markup("<b>Gate Synchronization</b>")
        advanced_grid.attach(sync_label, 0, 7, 4, 1)

        sync_gate_btn = self._gtk.Button("refresh", _("Sync Selected Gate"), "color3")
        sync_gate_btn.connect("clicked", self.show_sync_dialog)
        advanced_grid.attach(sync_gate_btn, 0, 8, 4, 1)

        # Device management section
        device_label = Gtk.Label()
        device_label.set_markup("<b>Device Management</b>")
        advanced_grid.attach(device_label, 0, 9, 4, 1)

        device_scan_btn = self._gtk.Button("refresh", _("Scan Devices"), "color3")
        device_scan_btn.connect("clicked", self.load_menu, 'device_scanner', _("Device Scanner"))
        advanced_grid.attach(device_scan_btn, 0, 10, 2, 1)

        device_list_btn = self._gtk.Button("list", _("Device List"), "color1")
        device_list_btn.connect("clicked", self.load_menu, 'device_list', _("Device List"))
        advanced_grid.attach(device_list_btn, 2, 10, 2, 1)

        return advanced_grid

    def create_device_scanner_panel(self):
        """Create the device scanner panel"""
        scanner_grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=False, row_spacing=10, column_spacing=5)

        # Header
        header_label = Gtk.Label()
        header_label.set_markup("<big><b>ACE Device Scanner</b></big>")
        header_label.set_halign(Gtk.Align.START)
        scanner_grid.attach(header_label, 0, 0, 4, 1)

        # Scan button
        scan_btn = self._gtk.Button("refresh", _("Scan for Devices"), "color3")
        scan_btn.connect("clicked", self.scan_for_devices)
        scanner_grid.attach(scan_btn, 0, 1, 4, 1)

        # Results display area (scrollable)
        self.labels['scan_results_box'] = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        scroll = self._gtk.ScrolledWindow()
        scroll.set_min_content_height(300)
        scroll.add(self.labels['scan_results_box'])
        scanner_grid.attach(scroll, 0, 2, 4, 1)

        # Apply button (initially hidden/disabled)
        self.labels['scan_apply_btn'] = self._gtk.Button("complete", _("Apply Configuration"), "color4")
        self.labels['scan_apply_btn'].connect("clicked", self.apply_device_scan)
        self.labels['scan_apply_btn'].set_sensitive(False)
        scanner_grid.attach(self.labels['scan_apply_btn'], 0, 3, 4, 1)

        return scanner_grid

    def create_device_list_panel(self):
        """Create the device list panel"""
        list_grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=False, row_spacing=10, column_spacing=5)

        # Header
        header_label = Gtk.Label()
        header_label.set_markup("<big><b>ACE Devices</b></big>")
        header_label.set_halign(Gtk.Align.START)
        list_grid.attach(header_label, 0, 0, 4, 1)

        # Refresh button
        refresh_btn = self._gtk.Button("refresh", _("Refresh"), "color3")
        refresh_btn.connect("clicked", self.refresh_device_list)
        list_grid.attach(refresh_btn, 0, 1, 4, 1)

        # Device list display (scrollable)
        self.labels['device_list_box'] = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        scroll = self._gtk.ScrolledWindow()
        scroll.set_min_content_height(300)
        scroll.add(self.labels['device_list_box'])
        list_grid.attach(scroll, 0, 2, 4, 1)

        return list_grid

    def create_gate_config_panel(self):
        """Create the gate configuration panel with material, color, and temperature selection"""
        config_grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=False, row_spacing=10, column_spacing=5)

        # Header with gate title on left and selection indicator on right
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)

        # Gate title (left)
        self.labels['config_gate_header'] = Gtk.Label(halign=Gtk.Align.START, hexpand=True)
        self.labels['config_gate_header'].set_markup("<big><b>Configure Gate 0</b></big>")

        # Selection indicator (right) - shows current material + color + temp
        indicator_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        indicator_box.set_halign(Gtk.Align.END)

        # Material label in indicator
        self.labels['config_indicator_material'] = Gtk.Label()
        self.labels['config_indicator_material'].set_markup("<b>PLA</b>")

        # Temperature label in indicator
        self.labels['config_indicator_temp'] = Gtk.Label()
        self.labels['config_indicator_temp'].set_markup("<small>230°C</small>")

        # Color swatch in indicator (donut style, 2x gate spool icons: 140x140)
        self.labels['config_indicator_color'] = Gtk.DrawingArea()
        self.labels['config_indicator_color'].set_size_request(140, 140)
        self.labels['config_indicator_color'].connect("draw", self.draw_config_indicator_color)

        indicator_box.pack_start(self.labels['config_indicator_material'], False, False, 0)
        indicator_box.pack_start(self.labels['config_indicator_temp'], False, False, 0)
        indicator_box.pack_start(self.labels['config_indicator_color'], False, False, 0)

        header_box.pack_start(self.labels['config_gate_header'], True, True, 0)
        header_box.pack_start(indicator_box, False, False, 0)

        config_grid.attach(header_box, 0, 0, 4, 1)

        # Material selection
        material_label = Gtk.Label(_("Material"))
        config_grid.attach(material_label, 0, 1, 4, 1)

        # Material buttons grid
        materials = ['PLA', 'ABS', 'ASA', 'PETG', 'TPU', 'PA', 'PC', 'PVA']
        material_grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=True, row_spacing=5, column_spacing=5)
        self.material_buttons = {}

        for j, mat in enumerate(materials):
            btn = Gtk.Button(label=mat)
            btn.connect("clicked", self.select_config_material, mat)
            btn.get_style_context().add_class("ace-material-select-btn")
            self.material_buttons[mat] = btn
            material_grid.attach(btn, j % 4, j // 4, 1, 1)

        config_grid.attach(material_grid, 0, 2, 4, 1)

        # Color selection
        color_label = Gtk.Label(_("Color"))
        config_grid.attach(color_label, 0, 3, 4, 1)

        # Color picker grid (like img3)
        colors = [
            'FF0000', 'FF8000', 'FFFF00', '80FF00',  # Red, Orange, Yellow, Lime
            '00FF00', '00FF80', '00FFFF', '0080FF',  # Green, Cyan-green, Cyan, Light blue
            '0000FF', '8000FF', 'FF00FF', 'FF0080',  # Blue, Purple, Magenta, Pink
            'FFFFFF', '000000', '808080', 'C0C0C0'   # White, Black, Gray, Silver
        ]

        color_grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=True, row_spacing=5, column_spacing=5)
        self.color_swatches = {}

        for j, color_hex in enumerate(colors):
            color_btn = Gtk.DrawingArea()
            color_btn.set_size_request(40, 40)
            color_btn.connect("draw", self.draw_color_swatch_btn, color_hex)

            # Wrap in EventBox for click handling
            event_box = Gtk.EventBox()
            event_box.add(color_btn)
            event_box.connect("button-press-event", self.select_config_color, color_hex)

            self.color_swatches[color_hex] = color_btn
            color_grid.attach(event_box, j % 4, j // 4, 1, 1)

        config_grid.attach(color_grid, 0, 4, 4, 1)

        # Temperature selection
        temp_label = Gtk.Label(_("Temperature (°C)"))
        config_grid.attach(temp_label, 0, 5, 4, 1)

        # Temperature preset buttons
        temp_presets = [200, 210, 220, 230, 240, 250, 260, 270]
        temp_grid = Gtk.Grid(column_homogeneous=True, row_homogeneous=True, row_spacing=5, column_spacing=5)
        self.temp_buttons = {}

        for j, temp in enumerate(temp_presets):
            btn = Gtk.Button(label=str(temp))
            btn.connect("clicked", self.select_config_temp, temp)
            btn.get_style_context().add_class("ace-temp-select-btn")
            self.temp_buttons[temp] = btn
            temp_grid.attach(btn, j % 4, j // 4, 1, 1)

        config_grid.attach(temp_grid, 0, 6, 4, 1)

        # Apply button
        apply_btn = self._gtk.Button("complete", _("Apply"), "color3")
        apply_btn.connect("clicked", self.apply_gate_config)
        config_grid.attach(apply_btn, 0, 7, 4, 1)

        # Store selected values
        self.config_material = "PLA"
        self.config_color = "FFFFFF"
        self.config_temp = 230

        return config_grid

    def draw_color_swatch_btn(self, widget, cr, color_hex):
        """Draw a color swatch button"""
        try:
            if len(color_hex) == 6:
                r = int(color_hex[0:2], 16) / 255.0
                g = int(color_hex[2:4], 16) / 255.0
                b = int(color_hex[4:6], 16) / 255.0
            else:
                r = g = b = 0.5
        except (ValueError, IndexError):
            r = g = b = 0.5

        width = widget.get_allocated_width()
        height = widget.get_allocated_height()

        # Fill with color
        cr.set_source_rgb(r, g, b)
        cr.rectangle(2, 2, width - 4, height - 4)
        cr.fill()

        # Check if this color is selected
        is_selected = hasattr(self, 'config_color') and self.config_color == color_hex

        if is_selected:
            # Draw thick white border for selection
            cr.set_source_rgb(1, 1, 1)
            cr.set_line_width(3)
            cr.rectangle(2, 2, width - 4, height - 4)
            cr.stroke()

            # Draw checkmark
            cr.set_source_rgb(1, 1, 1)
            cr.set_line_width(2)
            cx, cy = width / 2, height / 2
            cr.move_to(cx - 6, cy)
            cr.line_to(cx - 2, cy + 4)
            cr.line_to(cx + 6, cy - 4)
            cr.stroke()
        else:
            # Normal border
            cr.set_source_rgb(0.6, 0.6, 0.6)
            cr.set_line_width(1)
            cr.rectangle(2, 2, width - 4, height - 4)
            cr.stroke()

        return False

    def draw_config_indicator_color(self, widget, cr):
        """Draw the color indicator in the header (donut style like gate spool icons)"""
        import math

        try:
            color_hex = self.config_color if hasattr(self, 'config_color') else 'FFFFFF'
            if len(color_hex) == 6:
                r = int(color_hex[0:2], 16) / 255.0
                g = int(color_hex[2:4], 16) / 255.0
                b = int(color_hex[4:6], 16) / 255.0
            else:
                r = g = b = 0.5
        except (ValueError, IndexError):
            r = g = b = 0.5

        width = widget.get_allocated_width()
        height = widget.get_allocated_height()
        center_x = width / 2
        center_y = height / 2
        outer_radius = min(width, height) / 2 - 2
        inner_radius = outer_radius * 0.45

        # Draw outer circle (spool) with filament color
        cr.set_source_rgb(r, g, b)
        cr.arc(center_x, center_y, outer_radius, 0, 2 * math.pi)
        cr.fill()

        # Draw inner circle (center hole) - darker background
        cr.set_source_rgb(0.1, 0.1, 0.1)
        cr.arc(center_x, center_y, inner_radius, 0, 2 * math.pi)
        cr.fill()

        # Draw white border on outer circle
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(2)
        cr.arc(center_x, center_y, outer_radius, 0, 2 * math.pi)
        cr.stroke()

        # Draw white border on inner circle
        cr.arc(center_x, center_y, inner_radius, 0, 2 * math.pi)
        cr.stroke()

        return False

    def select_config_material(self, widget, material):
        """Select material for gate configuration"""
        self.config_material = material
        logging.info(f"Selected material: {material}")
        # Update button styling
        for mat, btn in self.material_buttons.items():
            ctx = btn.get_style_context()
            if mat == material:
                ctx.add_class("button_active")
            else:
                ctx.remove_class("button_active")
        # Update header indicator
        if 'config_indicator_material' in self.labels:
            self.labels['config_indicator_material'].set_markup(f"<b>{material}</b>")

    def select_config_color(self, widget, event, color_hex):
        """Select color for gate configuration"""
        self.config_color = color_hex
        logging.info(f"Selected color: {color_hex}")
        # Redraw all swatches to update selection indicator
        for swatch in self.color_swatches.values():
            swatch.queue_draw()
        # Update header indicator
        if 'config_indicator_color' in self.labels:
            self.labels['config_indicator_color'].queue_draw()
        return True

    def select_config_temp(self, widget, temp):
        """Select temperature for gate configuration"""
        self.config_temp = temp
        logging.info(f"Selected temperature: {temp}")
        # Update button styling
        for t, btn in self.temp_buttons.items():
            ctx = btn.get_style_context()
            if t == temp:
                ctx.add_class("button_active")
            else:
                ctx.remove_class("button_active")
        # Update header indicator
        if 'config_indicator_temp' in self.labels:
            self.labels['config_indicator_temp'].set_markup(f"<small>{temp}°C</small>")

    def apply_gate_config(self, widget):
        """Apply the gate configuration"""
        gate = self.selected_config_gate
        material = self.config_material
        color = self.config_color
        temp = self.config_temp

        logging.info(f"Applying gate config: Gate={gate}, Material={material}, Color={color}, Temp={temp}")
        self._screen._ws.klippy.gcode_script(
            f"ACE_GATE_MAP GATE={gate} COLOR={color} TYPE={material} TEMP={temp}"
        )

        # Go back to main ACE panel (unload internal menu)
        self.unload_menu()

    def update_dryer_status_label(self):
        """Update the dryer status display with simplified format"""
        dryer = self.ace_data.get('dryer_status', {})
        status = dryer.get('status', 'stop')
        target = dryer.get('target_temp', 0)
        remain = dryer.get('remain_time', 0)  # remain_time is in seconds
        current_temp = self.ace_data.get('temp', 0)

        if status == 'stop':
            status_text = '<span foreground="#859900"><b>Ready</b></span>'
            temp_text = f"{current_temp}°C"
            time_text = "--:--:--"
        else:
            if status == 'drying':
                status_text = '<span foreground="#cb4b16"><b>Drying</b></span>'
            elif status == 'heating':
                status_text = '<span foreground="#b58900"><b>Heating</b></span>'
            else:
                status_text = f'<span foreground="#cb4b16"><b>{status.capitalize()}</b></span>'

            temp_text = f"{current_temp}°C / {target}°C"
            hours = int(remain // 3600)
            mins = int((remain % 3600) // 60)
            secs = int(remain % 60)
            time_text = f"{hours:02d}:{mins:02d}:{secs:02d}"

        text = f"{status_text}\n{temp_text}\n{time_text}"

        if 'dryer_status_text' in self.labels:
            self.labels['dryer_status_text'].set_markup(text)

    def activate(self):
        """Called when panel becomes active"""
        pass

    def process_update(self, action, data):
        """Process status updates from Klipper"""
        if action != "notify_status_update":
            return

        if "ace" not in data:
            return

        ace = data["ace"]
        old_num_gates = self.ace_data.get('num_gates', 4)
        self.ace_data.update(ace)
        new_num_gates = self.ace_data.get('num_gates', 4)

        # Check if gate count changed (e.g., after device scan)
        if 'num_gates' in ace and new_num_gates != old_num_gates:
            logging.info(f"Gate count changed from {old_num_gates} to {new_num_gates}, rebuilding slots panel")
            self.rebuild_slots_panel()

        # Update temperature, time, and dryer status displays
        if 'temp' in ace or 'dryer_status' in ace:
            self.update_dryer_status_inline()
            self.update_temp_display()
            self.update_time_display()

        if 'endless_spool' in ace:
            self.labels['endless_spool'].set_active(ace['endless_spool'])

        # Update feed assist state from status
        if 'feed_assist_index' in ace:
            # Update local state to match actual status from Klipper
            was_active = self.feed_assist_active
            self.feed_assist_active = (ace['feed_assist_index'] != -1 and
                                      ace['feed_assist_index'] == self.selected_slot)

            # Update feed assist switch if it exists
            if 'feed_assist_switch' in self.labels:
                self.labels['feed_assist_switch'].set_active(self.feed_assist_active)

            # Update feed assist button if it exists
            if 'feed_assist_btn' in self.labels:
                btn_ctx = self.labels['feed_assist_btn'].get_style_context()
                if self.feed_assist_active:
                    if not btn_ctx.has_class("button_active"):
                        btn_ctx.add_class("button_active")
                else:
                    btn_ctx.remove_class("button_active")

        # Update slot displays (dynamic based on current gate count)
        num_gates = self.ace_data.get('num_gates', 4)
        for i in range(num_gates):
            if 'gate_color' in ace:
                # Redraw spool and color bar
                if f'color_{i}' in self.slot_widgets:
                    self.slot_widgets[f'color_{i}'].queue_draw()
                if f'colorbar_{i}' in self.slot_widgets:
                    self.slot_widgets[f'colorbar_{i}'].queue_draw()

            # Update material label with temperature
            if f'material_{i}' in self.slot_widgets:
                material = self.ace_data['gate_material'][i] or "Empty"
                temp = self.ace_data['gate_temp'][i] if i < len(self.ace_data['gate_temp']) else 230
                self.slot_widgets[f'material_{i}'].set_markup(f"<b>{material}</b> • <small>{temp}°C</small>")

            # Update status label
            if f'status_{i}' in self.slot_widgets:
                status = self.ace_data['active_gate'][i]
                status_label = self.slot_widgets[f'status_{i}']
                status_label.set_markup(f"<small>{status.capitalize()}</small>")
                # Update CSS class
                status_ctx = status_label.get_style_context()
                for state in ['empty', 'ready', 'loading', 'error']:
                    status_ctx.remove_class(f"ace-gate-status-{state}")
                status_ctx.add_class(f"ace-gate-status-{status}")

            # Update frame styling based on status
            if f'frame_{i}' in self.slot_widgets:
                frame_ctx = self.slot_widgets[f'frame_{i}'].get_style_context()
                # Remove all status classes
                frame_ctx.remove_class("ace-slot-empty")
                frame_ctx.remove_class("ace-slot-ready")
                frame_ctx.remove_class("ace-slot-selected")

                # Add appropriate classes
                status = self.ace_data['active_gate'][i]
                if status == 'empty':
                    frame_ctx.add_class("ace-slot-empty")
                elif status == 'ready':
                    frame_ctx.add_class("ace-slot-ready")

                if self.ace_data['selected_gate'] == i:
                    frame_ctx.add_class("ace-slot-selected")

        # Update filament path visualization
        if 'selected_gate' in ace or 'extruder_sensor' in ace or 'toolhead_sensor' in ace:
            if 'path_visualization' in self.labels:
                self.labels['path_visualization'].queue_draw()

        # Update dryer status panel
        if 'dryer_status' in ace:
            self.update_dryer_status_label()

    # === Device Management Methods ===

    def scan_for_devices(self, widget):
        """Scan for ACE devices"""
        logging.info("Scanning for ACE devices...")
        # Clear previous results
        for child in self.labels['scan_results_box'].get_children():
            self.labels['scan_results_box'].remove(child)

        # Add "Scanning..." message
        scanning_label = Gtk.Label(label="Scanning USB ports for ACE devices...")
        self.labels['scan_results_box'].pack_start(scanning_label, False, False, 5)
        self.labels['scan_results_box'].show_all()

        # Run ACE_SCAN_DEVICES command
        self._screen._ws.klippy.gcode_script("ACE_SCAN_DEVICES")

        # Note: Results will be shown in console
        # In a real implementation, we'd need to capture the command output
        # For now, show a message to check console
        GLib.timeout_add_seconds(2, self.show_scan_instructions)

    def show_scan_instructions(self):
        """Show instructions after scan"""
        for child in self.labels['scan_results_box'].get_children():
            self.labels['scan_results_box'].remove(child)

        info_label = Gtk.Label()
        info_label.set_markup(
            "<b>Scan Complete!</b>\n\n"
            "Please check the console output for device scan results.\n\n"
            "If new devices were found, click 'Apply Configuration' below\n"
            "to hot-reload the ACE configuration with the new devices."
        )
        info_label.set_line_wrap(True)
        info_label.set_max_width_chars(50)

        self.labels['scan_results_box'].pack_start(info_label, False, False, 10)
        self.labels['scan_results_box'].show_all()

        # Enable apply button
        self.labels['scan_apply_btn'].set_sensitive(True)

        return False  # Don't repeat

    def apply_device_scan(self, widget):
        """Apply device scan results (hot-reload configuration)"""
        logging.info("Applying device scan configuration...")
        self._screen._ws.klippy.gcode_script("ACE_SCAN_DEVICES APPLY=1")

        # Show success message
        for child in self.labels['scan_results_box'].get_children():
            self.labels['scan_results_box'].remove(child)

        success_label = Gtk.Label()
        success_label.set_markup(
            "<b>Configuration Applied!</b>\n\n"
            "ACE devices have been hot-reloaded.\n"
            "The UI will update shortly with the new gate count."
        )
        success_label.set_line_wrap(True)

        self.labels['scan_results_box'].pack_start(success_label, False, False, 10)
        self.labels['scan_results_box'].show_all()

        # Disable apply button
        self.labels['scan_apply_btn'].set_sensitive(False)

        # Go back to main menu after 3 seconds
        GLib.timeout_add_seconds(3, lambda: self.unload_menu())

    def refresh_device_list(self, widget):
        """Refresh the device list"""
        logging.info("Refreshing device list...")
        # Clear previous list
        for child in self.labels['device_list_box'].get_children():
            self.labels['device_list_box'].remove(child)

        # Add "Loading..." message
        loading_label = Gtk.Label(label="Loading device list...")
        self.labels['device_list_box'].pack_start(loading_label, False, False, 5)
        self.labels['device_list_box'].show_all()

        # Run ACE_LIST_DEVICES command
        self._screen._ws.klippy.gcode_script("ACE_LIST_DEVICES")

        # Show instructions
        GLib.timeout_add_seconds(1, self.show_device_list_instructions)

    def show_device_list_instructions(self):
        """Show device list instructions"""
        for child in self.labels['device_list_box'].get_children():
            self.labels['device_list_box'].remove(child)

        info_label = Gtk.Label()
        info_label.set_markup(
            "<b>Device List</b>\n\n"
            "Please check the console output for the complete device list.\n\n"
            "The list shows all configured ACE devices with their:\n"
            "• Device ID\n"
            "• Serial port\n"
            "• Gate offset (which gates this device provides)\n"
            "• Connection status"
        )
        info_label.set_line_wrap(True)
        info_label.set_max_width_chars(50)
        info_label.set_halign(Gtk.Align.START)

        self.labels['device_list_box'].pack_start(info_label, False, False, 10)
        self.labels['device_list_box'].show_all()

        return False

    # === Gate Sync Methods ===

    def show_sync_dialog(self, widget):
        """Show the sync selected gate dialog"""
        dialog = self.create_sync_dialog()
        dialog.show_all()

        response = dialog.run()

        if response == Gtk.ResponseType.OK:
            # Find which radio button is selected
            selected_gate = -1
            for gate_index, radio in self.sync_radio_buttons.items():
                if radio.get_active():
                    selected_gate = gate_index
                    break

            # Apply sync
            self.apply_sync(selected_gate)

        dialog.destroy()

    def create_sync_dialog(self):
        """Create dialog for syncing selected gate"""
        dialog = Gtk.Dialog(
            title=_("Sync Selected Gate"),
            transient_for=self._screen,
            flags=0
        )
        dialog.set_default_size(400, 500)

        content = dialog.get_content_area()
        content.set_spacing(10)
        content.set_margin_start(15)
        content.set_margin_end(15)
        content.set_margin_top(15)
        content.set_margin_bottom(15)

        # Header label
        header = Gtk.Label()
        header.set_markup("<b>Set which gate is currently loaded</b>\n<small>to match the physical state</small>")
        header.set_line_wrap(True)
        header.set_halign(Gtk.Align.START)
        content.pack_start(header, False, False, 10)

        # Scrollable area for gates
        scroll = self._gtk.ScrolledWindow()
        scroll.set_min_content_height(300)

        # Radio button group
        gate_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)

        # Track radio buttons
        self.sync_radio_buttons = {}
        radio_group = None

        # None option (unload all)
        none_radio = Gtk.RadioButton.new_with_label_from_widget(radio_group, "None (Unloaded)")
        none_radio.set_name("-1")
        self.sync_radio_buttons[-1] = none_radio
        radio_group = none_radio
        gate_list.pack_start(none_radio, False, False, 5)

        # Separator
        gate_list.pack_start(Gtk.Separator(), False, False, 5)

        # Gates
        num_gates = self.ace_data.get('num_gates', 4)
        current_selected = self.ace_data.get('selected_gate', -1)

        for i in range(num_gates):
            # Get gate info
            material = self.ace_data['gate_material'][i] or "Empty"
            color = self.ace_data['gate_color'][i] or "FFFFFF"
            temp = self.ace_data['gate_temp'][i] if i < len(self.ace_data['gate_temp']) else 230

            # Create radio button with gate info
            label_text = f"Gate {i} - {material} ({temp}°C)"
            gate_radio = Gtk.RadioButton.new_with_label_from_widget(radio_group, label_text)
            gate_radio.set_name(str(i))

            # Create horizontal box with radio button and color swatch
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)

            # Color swatch
            color_draw = Gtk.DrawingArea()
            color_draw.set_size_request(20, 20)
            color_draw.connect("draw", self.draw_sync_color_swatch, color)

            box.pack_start(gate_radio, True, True, 0)
            box.pack_start(color_draw, False, False, 0)

            gate_list.pack_start(box, False, False, 5)
            self.sync_radio_buttons[i] = gate_radio

            # Pre-select current gate
            if i == current_selected:
                gate_radio.set_active(True)

        # If nothing selected, pre-select "None"
        if current_selected == -1:
            none_radio.set_active(True)

        scroll.add(gate_list)
        content.pack_start(scroll, True, True, 0)

        # Buttons
        dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(_("Apply"), Gtk.ResponseType.OK)

        return dialog

    def draw_sync_color_swatch(self, widget, cr, color_hex):
        """Draw a small color swatch for the sync dialog"""
        width = widget.get_allocated_width()
        height = widget.get_allocated_height()

        # Parse hex color
        try:
            r = int(color_hex[0:2], 16) / 255
            g = int(color_hex[2:4], 16) / 255
            b = int(color_hex[4:6], 16) / 255
        except:
            r, g, b = 1, 1, 1  # White fallback

        # Draw filled rectangle
        cr.set_source_rgb(r, g, b)
        cr.rectangle(0, 0, width, height)
        cr.fill()

        # Draw border
        cr.set_source_rgb(1, 1, 1)
        cr.set_line_width(1)
        cr.rectangle(0, 0, width, height)
        cr.stroke()

        return False

    def apply_sync(self, gate_index):
        """Apply the gate sync (update selected gate)"""
        logging.info(f"Syncing selected gate to: {gate_index}")

        # Execute ACE_SET_SELECTED command
        self._screen._ws.klippy.gcode_script(f"ACE_SET_SELECTED GATE={gate_index}")

        # Show confirmation
        if gate_index == -1:
            msg = "Synced: No gate selected (Unloaded)"
        else:
            material = self.ace_data['gate_material'][gate_index] or "Empty"
            msg = f"Synced to Gate {gate_index} ({material})"

        self._screen.show_popup_message(msg, level=1)

    # === Command Methods ===

    def select_tool(self, widget, tool_index):
        """Select and load a tool"""
        logging.info(f"Selecting tool T{tool_index}")
        self._screen._ws.klippy.gcode_script(f"T{tool_index}")
        self.selected_slot = tool_index

    def toggle_endless_spool(self, switch, gparam):
        """Toggle endless spool mode"""
        enable = 1 if switch.get_active() else 0
        logging.info(f"Setting endless spool to {enable}")
        self._screen._ws.klippy.gcode_script(f"ACE_ENDLESS_SPOOL ENABLE={enable}")

    def toggle_feed_assist(self, widget):
        """Toggle feed assist for the selected slot"""
        if self.feed_assist_active:
            logging.info("Disabling feed assist")
            self._screen._ws.klippy.gcode_script(f"ACE_DISABLE_FEED_ASSIST INDEX={self.selected_slot}")
            self.feed_assist_active = False
            self.labels['feed_assist_btn'].get_style_context().remove_class("button_active")
        else:
            logging.info(f"Enabling feed assist for slot {self.selected_slot}")
            self._screen._ws.klippy.gcode_script(f"ACE_ENABLE_FEED_ASSIST INDEX={self.selected_slot}")
            self.feed_assist_active = True
            self.labels['feed_assist_btn'].get_style_context().add_class("button_active")

    def retract_current(self, widget):
        """Retract filament from current slot"""
        if self.ace_data['selected_gate'] >= 0:
            index = self.ace_data['selected_gate']
            logging.info(f"Retracting from slot {index}")
            self._screen._ws.klippy.gcode_script(f"ACE_RETRACT INDEX={index} LENGTH=100 SPEED=50")
        else:
            self._screen.show_popup_message(_("No slot selected"))

    def set_dryer_temp(self, widget, temp):
        """Set dryer temperature selection"""
        # Update button styles
        for t in self.dryer_temps:
            if f'dryer_temp_{t}' in self.labels:
                ctx = self.labels[f'dryer_temp_{t}'].get_style_context()
                if int(t) == temp:
                    ctx.add_class("horizontal_togglebuttons_active")
                else:
                    ctx.remove_class("horizontal_togglebuttons_active")
        self.dryer_temp = temp

    def set_dryer_duration(self, widget):
        """Set dryer duration from scale"""
        self.dryer_duration = int(widget.get_value())

    def start_drying(self, widget):
        """Start the dryer"""
        logging.info(f"Starting dryer: {self.dryer_temp}°C for {self.dryer_duration} minutes")
        self._screen._ws.klippy.gcode_script(
            f"ACE_START_DRYING TEMP={self.dryer_temp} DURATION={self.dryer_duration}"
        )

    def stop_drying(self, widget):
        """Stop the dryer"""
        logging.info("Stopping dryer")
        self._screen._ws.klippy.gcode_script("ACE_STOP_DRYING")

    def manual_feed(self, widget):
        """Manually feed filament"""
        index = self.labels['slot_combo'].get_active()
        length = int(self.labels['length_entry'].get_value())
        speed = int(self.labels['speed_entry'].get_value())

        logging.info(f"Manual feed: slot={index}, length={length}, speed={speed}")
        self._screen._ws.klippy.gcode_script(f"ACE_FEED INDEX={index} LENGTH={length} SPEED={speed}")

    def manual_retract(self, widget):
        """Manually retract filament"""
        index = self.labels['slot_combo'].get_active()
        length = int(self.labels['length_entry'].get_value())
        speed = int(self.labels['speed_entry'].get_value())

        logging.info(f"Manual retract: slot={index}, length={length}, speed={speed}")
        self._screen._ws.klippy.gcode_script(f"ACE_RETRACT INDEX={index} LENGTH={length} SPEED={speed}")

    def show_gate_config(self, widget):
        """Show gate configuration panel for first gate"""
        self.open_gate_config(widget, 0)
