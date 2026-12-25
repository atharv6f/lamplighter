// The page in place of a route the gate shut says which side is older and
// that Lamplighter can be updated from there.

import Core
import Testing

@testable import Screens

@Test func anOlderServiceIsSaidToBeOlderAndOffersTheUpdate() {
    #expect(
        NeedsNewerWords.title(.notOfferedHere) == "Lamplighter on this Mac is older than this app")
    #expect(NeedsNewerWords.reason(.notOfferedHere).text.contains("Updating it"))
    #expect(NeedsNewerWords.update == "Update Lamplighter")
}

@Test func anOlderAppIsSaidToBeOlder() {
    #expect(NeedsNewerWords.title(.notInThisApp) == "This needs a newer Lamplighter app")
    #expect(NeedsNewerWords.reason(.notInThisApp).text.contains("no page for this"))
}
