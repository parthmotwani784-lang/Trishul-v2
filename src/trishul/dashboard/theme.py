"""Shared presentation tokens for the offline shell and terminal."""

THEME_CSS = """
:root {
  color-scheme: light dark;
  --bg: light-dark(#f2f5f9,#0b111b);
  --surface: light-dark(#fff,#111b2a);
  --subtle: light-dark(#f6f8fc,#0e1725);
  --raised: light-dark(#e9eff6,#18263a);
  --line: light-dark(#d5dfeb,#293951);
  --text: light-dark(#17253a,#eaf1fa);
  --muted: light-dark(#4c6078,#aabbd0);
  --accent: light-dark(#006b66,#77e0d0);
  --selection: light-dark(#e0f2ef,#163532);
  --warning: light-dark(#815009,#ffce83);
  --warning-bg: light-dark(#fff4df,#302419);
  --danger: light-dark(#942e33,#ffa8a2);
  --danger-bg: light-dark(#fcecee,#382329);
}
:root[data-theme="light"] {color-scheme:light}
:root[data-theme="dark"] {color-scheme:dark}
:focus-visible {outline:2px solid var(--accent);outline-offset:2px}
"""

THEME_OPTIONS = (
    '<option value="system">System</option>'
    '<option value="dark">Dark</option>'
    '<option value="light">Light</option>'
)
