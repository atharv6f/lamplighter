// Where a dragged tab would go, and how the others make room.

import Testing

@testable import Core

private func dragged(_ from: Int, by distance: Double) -> TabDrag {
    var drag = TabDrag(from: from, widths: [100, 60, 80])
    drag.moves(by: distance)
    return drag
}

@Test func aTabTakesThePlaceOfOneItCoversHalfOf() {
    #expect(dragged(0, by: 30).place == 0)
    #expect(dragged(0, by: 31).place == 1)
    #expect(dragged(0, by: 100).place == 1)
    #expect(dragged(0, by: 101).place == 2)
    #expect(dragged(2, by: -30).place == 2)
    #expect(dragged(2, by: -31).place == 1)
    #expect(dragged(2, by: -111).place == 0)
}

@Test func theOthersMakeRoomForIt() {
    let right = dragged(0, by: 50)
    #expect((0...2).map { right.shift(of: $0) } == [50, -100, 0])
    let left = dragged(2, by: -120)
    #expect((0...2).map { left.shift(of: $0) } == [80, 80, -120])
}

@Test func aTabStaysInItsRowAndSettlesInItsPlace() {
    #expect(dragged(1, by: 500).moved == 80)
    #expect(dragged(1, by: -500).moved == -100)
    for (distance, end) in [(500.0, 80.0), (45, 80), (10, 0), (-500, -100), (-60, -100)] {
        var drag = dragged(1, by: distance)
        drag.settles()
        #expect(drag.moved == end, "\(distance)")
    }
}
