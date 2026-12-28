// The places of the words a search looked for in a row, whatever their case.

import Testing

@testable import Core

@Test func everyPlaceThatHoldsAWordIsFound() {
    #expect(placesFound(["tide"], in: "Tides, and the TIDE table") == [0..<4, 15..<19])
    #expect(placesFound(["table", "tide"], in: "The tide table") == [9..<14, 4..<8])
}

@Test func wordsNotThereHaveNoPlace() {
    #expect(placesFound(["harbour"], in: "The tide table").isEmpty)
    #expect(placesFound([], in: "The tide table").isEmpty)
    #expect(placesFound(["tide"], in: "").isEmpty)
}

@Test func aCharacterOfManyPartsBeforeAWordCountsAsOne() {
    #expect(placesFound(["tide"], in: "👩‍👩‍👧 the tide") == [6..<10])
}
