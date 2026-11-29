# ADR-005: iOS 26 layout, kept behaviour

This note is separate from the admin-drafted artifacts note, which already uses the same number. The phone already requires iOS 26. This pass changes how MobiClues looks, not what an expedition does. The OpenAPI contract, the server, and the app icon stay as they are.

Liquid Glass is only for controls: the tab bar, the expedition accessory, toolbars, the fusion tray, the camera bar, and the chat composer. Photos, item cards, and message text stay on the solid `SurfaceCard` colour so the content stays readable. Each screen has one prominent action. Agent colours live in the asset catalogue with light, dark, and high-contrast variants, and every agent is also an SF Symbol plus its name. Tiers keep their letter and title, and only UR uses glass.

`MotionStyle` shortens score and reveal animation when Reduce Motion is on, and `AdaptiveGlass` uses a solid fill when Reduce Transparency is on. Haptics fire for a capture, a new score, a fusion, a clue, and a win. Image frames grow with Dynamic Type instead of staying at a fixed height. The camera preview, shutter, and face warning have labels and hints. Rows that contain buttons are no longer collapsed into one accessibility element.

The accessibility identifiers in `Support.swift`, and the fixture titles the UI tests look for, are unchanged.

## Retro pixel look

MobiClues is a learning game, so it now looks like one. The palette is warm: cream paper, dark brown ink, terracotta for the main action, and mustard and teal for highlights. Each colour has light, dark, and high-contrast variants. Cards, bubbles, and the main buttons use a stepped pixel frame with a hard shadow, and Increase Contrast thickens the outline.

Titles, tier letters, scores, and button labels use Pixelify Sans. The font is bundled in `ios/MobiClues/Fonts/` with its SIL Open Font License, and it scales with Dynamic Type through `relativeTo:`. Body text stays on the system font, because it is easier to read in long passages and because the pixel font has no Chinese characters.

The pixel art for onboarding, the themes, the empty inventory, and the card back was generated for this project. It shows only objects, with no people or faces, and VoiceOver skips it.

Tapping an inventory item opens a tarot-style card instead of the detail screen. The card shows the tier, picture, title, origin, a short description, and the score as stars, and Expand opens the full detail screen. With Reduce Motion on, the card fades in instead of flipping. In fuse mode, a tap still selects the item.

## iPad layout

MobiClues runs on both iPhone and iPad. The iPhone stays portrait-only. The iPad supports every orientation, so it works in Split View and Stage Manager.

Layouts follow the horizontal size class, not the device type. Compact width uses the iPhone layout, so an iPad in a narrow window gets the iPhone layout too. Regular width gets the iPad layout:

- The tab view uses `.sidebarAdaptable`. It shows a tab bar at the top in portrait, a sidebar in landscape, and the normal bottom tab bar on iPhone.
- On Play, the themes sit in a two-column grid. During an expedition, the round and clue panel sits beside the capture column.
- Inventory is a split view: the grid on the left and the item detail on the right. Expand on the tarot card fills the detail column instead of pushing a screen. `AppModel.openItem` picks the route. If the window narrows, the open item moves onto the navigation stack.
- Chat, onboarding, the reveal screens, and settings lists keep content to a readable width. Main buttons are capped at 440pt wide.

The camera uses `AVCaptureDevice.RotationCoordinator` to keep the preview, captured photos, and person-detection frames upright in landscape. The privacy checks are unchanged.
