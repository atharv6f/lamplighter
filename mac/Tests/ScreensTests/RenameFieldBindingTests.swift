// A rename's field reads and writes the typed name while the rename is open,
// and neither stops the app nor opens the rename again once it closed.

import SwiftUI
import Testing

@testable import Screens

/// The typed name, as a rename keeps it: nil while the rename is closed.
@MainActor private final class TypedName {
    var name: String?

    var binding: Binding<String?> {
        Binding(get: { self.name }, set: { self.name = $0 })
    }
}

@MainActor struct RenameFieldBindingTests {
    @Test func theFieldReadsAndWritesTheNameWhileTheRenameIsOpen() {
        let typed = TypedName()
        typed.name = "Plans"
        let field = typed.binding.typedName

        #expect(field.wrappedValue == "Plans")
        field.wrappedValue = "Trip plans"
        #expect(typed.name == "Trip plans")
    }

    @Test func theClosingFieldReadsEmptyOnceTheRenameClosed() {
        let typed = TypedName()
        typed.name = "Plans"
        let field = typed.binding.typedName

        typed.name = nil
        #expect(field.wrappedValue == "")
    }

    @Test func aLateWriteFromTheClosingFieldLeavesTheRenameClosed() {
        let typed = TypedName()
        typed.name = "Plans"
        let field = typed.binding.typedName

        typed.name = nil
        field.wrappedValue = "Trip plans"
        #expect(typed.name == nil)
    }
}
