// Made-up whiteboards, and what a board that is easy to read never has.

import Foundation
import LinkRecords

@testable import Core

let boardLook = ArtifactLook(
    name: "Plain", pageColor: "#fbfaf8", textColor: "#2b2d2e", quietColor: "#6b6e70",
    accentColor: "#3f6672", headingFont: "Newsreader", textFont: "Helvetica Neue",
    headingSize: 26, textSize: 14, spacing: .normal, corners: 10)

/// A box dragged this far on a board that goes one way and is laid out so.
func spot(_ x: Double, _ y: Double, way: Board.Way = .down, sideBySide: Bool = false)
    -> Board.Spot
{
    Board.Spot(
        x: x, y: y, arrangement: .init(way: way, sideBySide: sideBySide), boardWay: way)
}

/// A board from lines such as `a > b: yes`. A box's words are its key unless
/// `words` has others.
func board(
    _ lines: [String], way: Board.Way = .down, words: [String: String] = [:],
    shapes: [String: Board.Shape] = [:], groups: [String: String] = [:],
    spots: [String: Board.Spot] = [:], alone: [String] = []
) -> Board {
    var keys: [String] = []
    var arrows: [Board.Arrow] = []
    for line in lines {
        let said = line.components(separatedBy: ": ")
        let ends = said[0].components(separatedBy: " > ")
        keys += ends.filter { !keys.contains($0) }
        arrows.append(
            Board.Arrow(
                part: "arrow \(arrows.count)", from: ends[0], to: ends[1],
                text: said.count > 1 ? said[1] : ""))
    }
    keys += alone
    var names: [String] = []
    for key in keys { if let name = groups[key], !names.contains(name) { names.append(name) } }
    return Board(
        title: "Moving day", way: way,
        boxes: keys.map {
            Board.Box(
                part: "box \($0)", key: $0, text: words[$0] ?? $0, shape: shapes[$0] ?? .box,
                group: groups[$0].map { "group \($0)" }, spot: spots[$0])
        }, groups: names.map { Board.Group(part: "group \($0)", name: $0) }, arrows: arrows)
}

extension BoardLayout {
    func rect(_ key: String) -> BoardRect {
        boxes.first { $0.box.key == key }!.rect
    }

    /// What lies on something it must not, in words. It is worked out here
    /// from where things stand, and not taken from the layout's own count.
    var clashes: [String] {
        var clashes: [String] = []
        for (at, one) in boxes.enumerated() {
            for other in boxes[(at + 1)...] where one.rect.overlaps(other.rect) {
                clashes.append("\(one.box.key) on \(other.box.key)")
            }
        }
        for arrow in arrows {
            let name = "\(arrow.arrow.from) > \(arrow.arrow.to)"
            for box in boxes where ![arrow.arrow.from, arrow.arrow.to].contains(box.box.key) {
                let pieces = zip(arrow.points, arrow.points.dropFirst())
                if pieces.contains(where: { box.rect.isCrossed(from: $0, to: $1) }) {
                    clashes.append("\(name) through \(box.box.key)")
                }
            }
            guard let words = arrow.words else { continue }
            for box in boxes where words.overlaps(box.rect) {
                clashes.append("words of \(name) on \(box.box.key)")
            }
            for group in groups where words.overlaps(group.name) {
                clashes.append("words of \(name) on \(group.group.name)")
            }
            for other in arrows where other.arrow != arrow.arrow {
                let pieces = zip(other.points, other.points.dropFirst())
                if pieces.contains(where: { words.isCrossed(from: $0, to: $1) }) {
                    clashes.append(
                        "\(other.arrow.from) > \(other.arrow.to) through words of \(name)")
                }
            }
        }
        for (at, one) in groups.enumerated() {
            for other in groups[(at + 1)...] where one.name.overlaps(other.name) {
                clashes.append("\(one.group.name) on \(other.group.name)")
            }
        }
        let words = arrows.compactMap(\.words)
        for (at, one) in words.enumerated() where words[(at + 1)...].contains(where: one.overlaps) {
            clashes.append("words on words")
        }
        return clashes
    }
}
