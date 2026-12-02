# ADR 022 — Keyboard layout on mobile

Chat, forms, and modal sheets measure their bounds in window coordinates. When a docked keyboard appears, the screen reserves the overlap between its bottom edge and the keyboard’s top edge. A native window that already resized to the keyboard needs zero additional padding. The same calculation accounts for stack headers, tab bars, and sheet origins on iOS. The normal safe-area insets continue to protect the home indicator when typing ends.

Text-entry dialogs use full-screen presentation on iOS. UIKit can present a page sheet at an offset inside its window, while React Native’s modal layout reports the sheet’s size. Full-screen presentation gives a prediction, guess, or trade form the same origin as the keyboard.

The form scroll view brings the focused field into its visible bounds after focus or layout changes. A pinned action sits outside that scroll view and above the keyboard. In Chat the transcript can shrink while the composer stays accessible. The session library and the chat transcript each own their keyboard layout when displayed.
