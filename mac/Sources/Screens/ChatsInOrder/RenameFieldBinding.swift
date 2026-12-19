// A rename's field is bound to the name being typed, which goes back to nil
// once the rename closes. SwiftUI's `Binding($name)` force-unwraps on every
// read, and the closing field is read once more after the name went nil:
// that stopped the app when a chat's new name was saved with Return.

import SwiftUI

extension Binding where Value == String? {
    /// The name while the rename is open. It reads as an empty field once the
    /// rename closed, and a late write from the closing field does not open
    /// the rename again.
    var typedName: Binding<String> {
        Binding<String>(
            get: { wrappedValue ?? "" },
            set: { typed in
                if wrappedValue != nil { wrappedValue = typed }
            }
        )
    }
}
