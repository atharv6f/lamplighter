// The wrapping row's arithmetic: parts stay on a line while they fit, a part
// that would pass the edge starts the next line, and a part wider than the
// whole row has a line of its own, offered the row's width so its words wrap.

import CoreGraphics
import SwiftUI
import Testing

@testable import Design

private let row = FlowRow(spacing: 10)

private func size(_ width: CGFloat, _ height: CGFloat = 20) -> CGSize {
    CGSize(width: width, height: height)
}

@Test func partsThatFitStayOnOneLine() {
    let lines = row.lines(of: [size(40), size(40), size(40)], within: 140)
    #expect(lines.map(\.parts) == [[0, 1, 2]])
    #expect(lines[0].width == 140)
}

@Test func aPartThatWouldPassTheEdgeStartsTheNextLine() {
    let lines = row.lines(of: [size(40), size(40), size(41, 30)], within: 140)
    #expect(lines.map(\.parts) == [[0, 1], [2]])
    #expect(lines.map(\.height) == [20, 30])
}

@Test func aPartWiderThanTheRowHasALineOfItsOwn() {
    let lines = row.lines(of: [size(200), size(40)], within: 100)
    #expect(lines.map(\.parts) == [[0], [1]])
}

@Test func aPartWiderThanTheRowIsOfferedTheRowsWidth() {
    let offer = FlowRow.offer(toPartOf: size(200), within: 100)
    #expect(offer == ProposedViewSize(width: 100, height: nil))
}

@Test func aPartThatFitsTheRowKeepsItsOwnSize() {
    #expect(FlowRow.offer(toPartOf: size(100), within: 100) == .unspecified)
    #expect(FlowRow.offer(toPartOf: size(200), within: .infinity) == .unspecified)
}

@Test func noPartsMakeNoLines() {
    #expect(row.lines(of: [], within: 100).isEmpty)
}

@Test func aRowPackedToTheTrailingEdgeEndsEachLineThere() {
    let trailing = FlowRow(spacing: 10, packedTo: .trailing)
    let lines = trailing.lines(of: [size(40), size(40)], within: 200)
    #expect(trailing.start(of: lines[0], from: 0, to: 200) == 110)
    #expect(row.start(of: lines[0], from: 0, to: 200) == 0)
    // A line wider than the row still starts at its leading edge.
    let wide = trailing.lines(of: [size(300)], within: 200)
    #expect(trailing.start(of: wide[0], from: 0, to: 200) == 0)
}
