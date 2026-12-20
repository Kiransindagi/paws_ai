# PAWS AI Dashboard - Liquid Glass Redesign Plan

## Overview
Redesign all six dashboard sections with premium Liquid Glass aesthetic using Qt/PySide6. Apply depth-based layering, glass morphism, cinematic animations, and accessibility-first design.

---

## Design System

### Color Palette (Dark Mode - Primary)
```
Background Base:       #0A0D14
Surface Dark:          #0E141E
Surface Mid:           #141C2E
Surface Light:         #1E2A40
Border Subtle:         rgba(255,255,255,0.06)
Border Default:        rgba(255,255,255,0.12)
Border Highlight:      rgba(255,255,255,0.24)
Text Primary:          #F0F4FA
Text Secondary:        #9AA6B8
Text Muted:            #6B7B94
Accent Blue:           #5E9EFF
Accent Cyan:           #00D4E6
Accent Green:          #4FD1A5
Accent Amber:          #FFB84D
Accent Rose:           #FF6B9D
Accent Violet:         #A885FF
```

### Glass Layer System
```
Depth 0 (Background):    Gradient mesh, blur 40px, opacity 0.4
Depth 1 (Atmosphere):    Glow blobs, blur 60px, opacity 0.15
Depth 2 (Decorations):   Floating orbs, blur 20px, opacity 0.1
Depth 3 (Cards/Content): Glass panels, blur 30px, rgba(255,255,255,0.08-0.12)
Depth 4 (Text/UI):       Crisp text, no blur, full opacity
Depth 5 (Overlays):      Tooltips, modals, blur 10px, elevated
```

### Glass Card Variants
```css
/* Elevated Glass - Primary content cards */
.glass-elevated {
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 rgba(255,255,255,0.12), stop:0.5 rgba(255,255,255,0.06), stop:1 rgba(255,255,255,0.03));
  border: 1px solid rgba(255,255,255,0.18);
  border-top: 1px solid rgba(255,255,255,0.35);
  border-radius: 20px;
  box-shadow: 0 20px 60px -10px rgba(0,0,0,0.4), 0 0 0 1px rgba(255,255,255,0.05) inset;
}

/* Subtle Glass - Secondary information */
.glass-subtle {
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 rgba(255,255,255,0.06), stop:1 rgba(255,255,255,0.02));
  border: 1px solid rgba(255,255,255,0.10);
  border-top: 1px solid rgba(255,255,255,0.20);
  border-radius: 16px;
}

/* Interactive Glass - Buttons, inputs */
.glass-interactive {
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 rgba(255,255,255,0.10), stop:1 rgba(255,255,255,0.04));
  border: 1px solid rgba(255,255,255,0.15);
  border-radius: 12px;
  transition: all 200ms cubic-bezier(0.4, 0, 0.2, 1);
}
.glass-interactive:hover {
  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
    stop:0 rgba(255,255,255,0.16), stop:1 rgba(255,255,255,0.08));
  border-color: rgba(255,255,255,0.28);
}
```

### Animation Specifications
- **Entrance**: Staggered 0.4s delay per card, ease-out-cubic
- **Hover Lift**: 4px translateY, shadow expansion, 200ms
- **Number Counter**: 800ms spring animation
- **Chart Draw**: 1200ms sequential bar reveal
- **Sidebar Transition**: 300ms slide + fade
- **Reduced Motion**: All animations < 0.01ms when prefers-reduced-motion

---

## Section Redesigns

### 1. Overview - "Command Center"
**Layout**: 3x2 responsive grid of stat cards + live pulse indicator
**Cards**:
- Monitoring Status (animated pulse ring)
- Pet Status (avatar + state badge)
- Active Time Today (large counter + trend sparkline)
- Idle Time Today (large counter)
- AI Connection (status dot + model badge)
- Latest Summary (date + preview)

**Animations**:
- Counter animations on load
- Pulse ring on monitoring card
- Sparkline draw animation
- Card entrance stagger (80ms each)

### 2. Activity - "Flow Visualization"
**Layout**: Two-column: Category breakdown (left) + Daily trend (right), Timeline below
**Charts**: 
- Category: Horizontal bars with gradient fill, animated draw
- Daily: Vertical bars with glass fill, hover tooltip
**Timeline**: Glass table rows with category chips, hover expansion

**Animations**:
- Bar chart sequential draw (staggered 60ms)
- Timeline row slide-in on data load
- Hover row lift + glow

### 3. AI Insights - "Intelligence Panel"
**Layout**: Status header + collapsible recommendation sections
**Sections**: Achievements, Distractions, Patterns, Suggestions, Priorities
**Each section**: Glass accordion with animated expand, icon + colored accent line

**Animations**:
- Accordion smooth height transition
- List item stagger fade-in
- Status dot pulse when connected

### 4. Memory - "Archive View"
**Layout**: Stats bar + sortable data table + retention controls
**Table**: Glass rows with date, active/idle badges, AI status chip, action menu
**Retention**: Glass input pairs with live validation, save confirmation toast

**Animations**:
- Table row staggered entrance
- Sort column smooth reorder
- Input focus glow expansion

### 5. Pet Studio - "Personality Lab"
**Layout**: Personality selector (glass cards), toggles (glass switches), sliders (glass tracks)
**Personality**: 4 glass cards with avatar preview, hover 3D tilt, selection ring
**Sliders**: Glass track with animated thumb, value bubble on drag

**Animations**:
- Personality card selection morph
- Slider thumb spring physics
- Toggle smooth slide
- Save button ripple

### 6. Privacy - "Control Center"
**Layout**: Two master toggles (glass switches), exclusion list (glass chips), danger zone
**Monitoring Toggle**: Large glass switch with status badge, confirmation dialog
**AI Toggle**: Glass switch with model selector dropdown
**Exclusions**: Removable glass chips with hover delete
**Danger Zone**: Red-accented glass card, double-confirm delete

**Animations**:
- Toggle thumb spring
- Chip removal slide + fade
- Danger card subtle pulse

---

## Technical Implementation

### Files to Modify
1. `paws_ai/dashboard/window.py` - Main window, styles, all section builders
2. `paws_ai/dashboard/charts.py` - Chart painting with glass aesthetics
3. `paws_ai/dashboard/data.py` - No changes needed (data layer)

### New Components Needed
- `GlassCard` - Enhanced with variants, hover lift, entrance animation
- `GlassSwitch` - Custom toggle with spring animation
- `GlassSlider` - Custom slider with glass track/thumb
- `GlassAccordion` - Collapsible section with smooth height animation
- `GlassChip` - Removable tag component
- `AnimatedCounter` - Number counting animation
- `PulseRing` - Animated status indicator
- `Sparkline` - Mini trend chart

### CSS Architecture
- Consolidate all styles into single stylesheet with CSS variables
- Use QSS for Qt-native styling (no external CSS)
- Organize by component type, not section

---

## Accessibility Checklist
- [ ] prefers-reduced-motion disables all animations
- [ ] Focus indicators on all interactive elements (3px accent outline)
- [ ] ARIA labels via setAccessibleName/Description
- [ ] Color contrast ≥ 4.5:1 for all text
- [ ] Keyboard navigation: Tab order, Enter/Space activation
- [ ] Screen reader announcements for dynamic content
- [ ] High contrast mode support (system palette detection)

---

## Performance Targets
- Initial paint < 100ms
- Section switch < 50ms
- 60fps animations (GPU-accelerated via QPropertyAnimation)
- Memory < 150MB for dashboard

---

## Implementation Order
1. **Foundation**: Update base styles, GlassCard variants, animation utilities
2. **Overview**: Stat cards, counters, pulse ring, sparkline
3. **Activity**: Charts rewrite, timeline table
4. **AI Insights**: Accordion sections, status header
5. **Memory**: Table, retention controls
6. **Pet Studio**: Personality cards, sliders, switches
7. **Privacy**: Toggles, chips, danger zone
8. **Polish**: Entrance animations, reduced motion, focus states, testing