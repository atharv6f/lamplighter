// The keyboard shortcuts page lists the key that opens the app from any app
// only while the owner has it on.

import Testing
import Words

@testable import Core

@Test func theKeyFromAnyAppIsListedOnlyWhileItIsOn() {
    let on = SetShortcuts.rows(openFromAnyApp: true).map(\.does)
    let off = SetShortcuts.rows(openFromAnyApp: false).map(\.does)
    #expect(on.contains(SetGeneralWords.openFromAnyApp))
    #expect(off == on.filter { $0 != SetGeneralWords.openFromAnyApp })
}
