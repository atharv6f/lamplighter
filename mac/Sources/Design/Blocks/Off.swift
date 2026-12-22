// A control that is off says why. A greyed button with no word on it left the
// owner guessing what was missing, so the reason goes in its tooltip.

import SwiftUI
import Words

extension View {
    /// Turns the control off while there is a reason to, and says the
    /// reason in its tooltip. With no reason the control is on and adds no
    /// tooltip of its own.
    public func off(_ why: AppWords?) -> some View {
        disabled(why != nil).help(Text(verbatim: why?.text ?? ""))
    }
}
