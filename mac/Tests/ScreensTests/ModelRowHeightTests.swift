// A model's row in a menu has room for its lines at every size of the text, so
// two models never run into each other.

import CoreGraphics
import Design
import LinkRecords
import Testing

@testable import Core
@testable import Screens

private func row(place: AccountTitle?) -> ModelPickRow {
    ModelPickRow(
        name: RecordText("Made-up model"), place: place, away: nil, isChosen: false,
        pick: .named("made-up"))
}

@MainActor @Test(arguments: [CGFloat(1), 1.25, 1.5])
func aModelsRowGrowsWithTheText(scale: CGFloat) {
    let name = TextRole.pairValue.lineHeight * scale
    let detail = TextRole.itemDetail.lineHeight * scale
    let alone = ModelPickRows.height(of: row(place: nil), atScale: scale)
    let placed = ModelPickRows.height(
        of: row(place: .words(ModelPickWords.onThisMac)), atScale: scale)
    // The same room over and under the words as at the text's own size.
    #expect(alone - name == 14)
    #expect(placed - name - detail == 14)
}
