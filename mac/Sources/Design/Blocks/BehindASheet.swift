// What lies behind an open sheet, such as the question before a delete: it
// takes no key and no press until the sheet closes, and looks as it did.

import SwiftUI

extension View {
    /// Takes every control in this view out of Tab's way while a sheet lies
    /// over it. Without this, Tab walks out of the sheet and Space presses what
    /// is behind it.
    public func liesBehindASheet(_ isCovered: Bool) -> some View {
        disabled(isCovered).environment(\.isBehindASheet, isCovered)
    }
}

extension EnvironmentValues {
    /// Whether a sheet lies over this part of the window.
    @Entry var isBehindASheet = false
}

/// Whether a control is drawn as one that can be pressed. A control behind a
/// sheet can't be, but it keeps the look it had: a page that turned pale when
/// a question opens would seem to change.
@MainActor @propertyWrapper
public struct LooksEnabled: DynamicProperty {
    @Environment(\.isEnabled) private var isEnabled
    @Environment(\.isBehindASheet) private var isBehindASheet
    /// SwiftUI doesn't watch it, so it can be written while a view is drawn.
    @State private var last = Look()

    private final class Look {
        var isEnabled = true
    }

    /// Reads the control's surroundings as it is drawn.
    public init() {}

    /// Whether it looks enabled. One first drawn behind a sheet does.
    public var wrappedValue: Bool {
        if !isBehindASheet { last.isEnabled = isEnabled }
        return last.isEnabled
    }
}
