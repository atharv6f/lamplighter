// The page in place of a route the gate shut says which side is older and
// the way on: the update for an older service, a new build for an older app.

import Core
import Testing

@testable import Screens

@Test func anOlderServiceIsSaidToBeOlderAndOffersTheUpdate() {
    #expect(
        NeedsNewerWords.title(.notOfferedHere) == "Lamplighter on this Mac is older than this app")
    #expect(NeedsNewerWords.reason(.notOfferedHere).text.contains("Updating it"))
    #expect(NeedsNewerWords.update == "Update Lamplighter")
}

@Test func anOlderAppIsSaidToNeedANewBuild() {
    #expect(NeedsNewerWords.title(.notInThisApp) == "This needs a newer Lamplighter app")
    #expect(NeedsNewerWords.reason(.notInThisApp).text.contains("no page for this"))
}
