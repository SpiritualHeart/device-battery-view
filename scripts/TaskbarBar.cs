using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;
using AtkBattery;

namespace AtkBatteryTray {
    // 固定在任务栏最右方的紧凑电量读数条（只读，不抢占焦点）。
    internal sealed class TaskbarBar : Form {
        sealed class Chip {
            internal string Icon;
            internal string Text;
            internal float TextWidth;
            internal float Width;
            internal bool Fresh;
            internal bool Low;
        }

        const float BarHeight = 30f;
        const float PaddingX = 11f;
        const float IconSize = 16f;
        const float IconTextGap = 6f;
        const float ChipGap = 16f;
        const float TextSize = 12f;
        const float Radius = 12f;

        readonly TrayContext owner;
        readonly System.Windows.Forms.Timer refresh = new System.Windows.Forms.Timer { Interval = 2000 };
        List<Chip> chips = new List<Chip>();
        float scale = 1f;
        float logicalWidth = 100f;
        string lastPlacementKey;

        internal TaskbarBar(TrayContext context) {
            owner = context;
            FormBorderStyle = FormBorderStyle.None;
            ShowInTaskbar = false;
            StartPosition = FormStartPosition.Manual;
            AutoScaleMode = AutoScaleMode.None;
            TopMost = true;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw, true);
            refresh.Tick += delegate {
                if (!Visible) return;
                Reposition();
                Invalidate();
            };
            refresh.Start();
            Reposition();
        }

        protected override bool ShowWithoutActivation { get { return true; } }

        protected override CreateParams CreateParams {
            get {
                var p = base.CreateParams;
                p.ExStyle |= 0x80;        // WS_EX_TOOLWINDOW：不在 Alt-Tab 中显示
                p.ExStyle |= 0x08000000;  // WS_EX_NOACTIVATE：不抢占焦点
                return p;
            }
        }

        protected override void OnHandleCreated(EventArgs e) {
            base.OnHandleCreated(e);
            Reposition();
            if (IsHandleCreated) UpdateRegion();
        }

        List<Chip> BuildChips() {
            var result = new List<Chip>();
            var layout = WirelessLayout.Build(owner, 0, 100000);
            int warning = DeviceSettings.Current.WarningThreshold;
            foreach (var card in layout.All) {
                if (card.Id == "empty") continue;
                var battery = card.Battery;
                string icon;
                switch (card.Kind) {
                    case "keyboard": icon = "keyboard"; break;
                    case "headset": icon = "headset"; break;
                    case "gamepad": icon = "gamepad"; break;
                    case "mouse": icon = "mouse"; break;
                    default: icon = "info"; break;
                }
                string text = battery != null && battery.Percent.HasValue ? (battery.Approximate ? "≈" : "") + battery.Percent.Value + "%" : "--";
                result.Add(new Chip {
                    Icon = icon, Text = text,
                    Fresh = battery != null && battery.Fresh,
                    Low = battery != null && battery.Fresh && battery.Percent.HasValue && battery.Percent.Value < warning
                });
            }
            if (result.Count == 0) result.Add(new Chip { Icon = "info", Text = "--", Fresh = false, Low = false });
            return result;
        }

        static string TextFamily(string text) {
            foreach (char c in text ?? "") if (c >= 0x2e80 && c <= 0x9fff) return "Microsoft YaHei UI";
            return "Segoe UI";
        }

        static float MeasureText(Graphics g, string text, float size) {
            using (var font = new Font(TextFamily(text), size, FontStyle.Bold, GraphicsUnit.Pixel))
            using (var format = new StringFormat { FormatFlags = StringFormatFlags.NoWrap })
                return g.MeasureString(text ?? "", font, int.MaxValue, format).Width;
        }

        void Measure(Graphics g, List<Chip> list, out float width) {
            float x = PaddingX;
            foreach (var chip in list) {
                chip.TextWidth = MeasureText(g, chip.Text, TextSize);
                chip.Width = IconSize + IconTextGap + chip.TextWidth + 2f;
                x += chip.Width + ChipGap;
            }
            width = x - ChipGap + PaddingX;
        }

        internal void Reposition() {
            var primary = Screen.PrimaryScreen.Bounds;
            scale = NativeDisplay.ScaleAt(new Point(primary.Left + primary.Width / 2, primary.Top + primary.Height / 2));
            chips = BuildChips();
            using (var g = Graphics.FromImage(new Bitmap(1, 1))) {
                float width;
                Measure(g, chips, out width);
                logicalWidth = width;
            }
            var physical = new Size(Math.Max(1, (int)Math.Ceiling(logicalWidth * scale)), Math.Max(1, (int)Math.Ceiling(BarHeight * scale)));
            var placement = TrayPanelPlacement.Fallback();
            var area = placement.WorkArea;
            int margin = (int)Math.Round(8 * scale);
            int x = area.Right - physical.Width - margin;
            int y = placement.Edge == TaskbarEdge.Top ? area.Top + margin : area.Bottom - physical.Height - margin;
            string key = area.ToString() + "|" + scale.ToString("F4", System.Globalization.CultureInfo.InvariantCulture) + "|" + logicalWidth.ToString("F1", System.Globalization.CultureInfo.InvariantCulture);
            bool moved = key != lastPlacementKey;
            if (moved || ClientSize != physical) {
                ClientSize = physical;
                if (IsHandleCreated) UpdateRegion();
                Location = new Point(Math.Max(area.Left, Math.Min(x, area.Right - physical.Width)), Math.Max(area.Top, Math.Min(y, area.Bottom - physical.Height)));
                lastPlacementKey = key;
            }
        }

        void UpdateRegion() {
            using (var path = Style.Round(new RectangleF(0, 0, logicalWidth, BarHeight), Radius)) {
                if (scale != 1f) using (var matrix = new Matrix()) { matrix.Scale(scale, scale); path.Transform(matrix); }
                var previous = Region;
                Region = new Region(path);
                if (previous != null) previous.Dispose();
            }
        }

        protected override void OnPaint(PaintEventArgs e) {
            base.OnPaint(e);
            var g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.AntiAliasGridFit;
            var saved = g.Save();
            g.ScaleTransform(scale, scale);
            PaintBar(g);
            g.Restore(saved);
        }

        void PaintBar(Graphics g) {
            bool dark = Style.Dark;
            var palette = ThemePalette.Current(dark);
            using (var shape = Style.Round(new RectangleF(0, 0, logicalWidth, BarHeight), Radius)) {
                using (var fill = new SolidBrush(palette.Card)) g.FillPath(fill, shape);
                using (var border = new Pen(palette.Border, 1)) g.DrawPath(border, shape);
            }
            float x = PaddingX;
            foreach (var chip in chips) {
                Color color = chip.Fresh ? palette.Foreground : palette.Muted;
                if (chip.Low) color = ThemePalette.LevelColor(10, dark);
                var iconRect = new RectangleF(x, (BarHeight - IconSize) / 2f, IconSize, IconSize);
                CompactRenderer.DrawSymbol(g, chip.Icon, iconRect, color);
                var textRect = new RectangleF(x + IconSize + IconTextGap, 0, chip.TextWidth + 2f, BarHeight);
                CompactRenderer.DrawLabel(g, chip.Text, textRect, TextSize, true, color, StringAlignment.Near, StringTrimming.None);
                x += chip.Width + ChipGap;
            }
        }

        protected override void Dispose(bool disposing) {
            if (disposing) refresh.Dispose();
            base.Dispose(disposing);
        }
    }
}
