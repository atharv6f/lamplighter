// A whiteboard changed by hand: what comes of each thing the page says you
// did, and the words you typed.

import Foundation
import LinkRecords

extension Board {
    /// What comes of the thing you did, on the board as `layout` shows it.
    /// Nil when it changes nothing. `newKey` gives the key of a new box.
    ///
    /// With the first thing you do, every box gets the place it is drawn in,
    /// and from then on none moves unless you move it.
    func deed(for said: BoardSaid, on layout: BoardLayout, newKey: () -> String) -> BoardDeed? {
        let pins = pins(on: layout)
        return with(pins).change(for: said, newKey: newKey)?.pinning(pins)
    }

    /// What "Copy" holds of this board, drawn as `layout`.
    func held(_ refs: [BoardRef], on layout: BoardLayout) -> BoardClip {
        BoardClip(board: with(pins(on: layout)), refs: refs)
    }

    /// Puts on this board what was copied, and copies what it put there: pasted
    /// again, it stands a little further on. Nil when nothing was copied.
    func pasted(_ clip: inout BoardClip, on layout: BoardLayout, newKey: () -> String)
        -> BoardDeed?
    {
        guard let deed = clip.board.copied(clip.refs, newKey: newKey) else { return nil }
        clip = BoardClip(board: clip.board.with(deed), refs: deed.picked)
        return deed.pinning(pins(on: layout))
    }

    /// The places code gave to what has none of its own.
    private func pins(on layout: BoardLayout) -> BoardDeed {
        var pins = BoardDeed()
        for placed in layout.boxes {
            let box = boxes.first { $0.key == placed.box.key }
            if let box, box.place == nil { pins.places[box.key] = placed.rect.saved }
        }
        for drawn in layout.drawings {
            let own = drawings.first { $0.part == drawn.part }
            if let own, own.shift != drawn.shift { pins.shifts[own.part] = drawn.shift }
        }
        return pins
    }

    private func change(for said: BoardSaid, newKey: () -> String) -> BoardDeed? {
        switch said {
        case .placed(let places, let shifts): moved(places, shifts)
        case .colored(let refs, let color): colored(keys(refs), color)
        case .added(let new): added(new, key: newKey())
        case .joined(let from, let to): joined(keys([from]), keys([to]))
        case .drew(let points):
            BoardDeed(drawings: [Drawing(part: Self.newPart(points), points: points)])
        case .removed(let refs): removed(refs)
        case .copied(let refs): copied(refs, newKey: newKey)
        case .linedUp(let refs): linedUp(keys(refs))
        case .grouped(let refs): grouped(keys(refs), name: freeName)
        case .ungrouped(let refs): grouped(keys(refs), name: "")
        case .tidied: boxes.isEmpty ? nil : BoardDeed(isTidied: true)
        case .calledOff, .held, .pasted, .undid, .redid, .typed, .draft: nil
        }
    }

    /// The keys of the boxes among these that are on the board.
    private func keys(_ refs: [BoardRef]) -> [String] {
        refs.compactMap { ref in
            part(of: ref) == nil ? nil : ref.boxKey
        }
    }

    private func moved(_ places: [BoardRef: BoardRect], _ shifts: [BoardRef: BoardPoint])
        -> BoardDeed?
    {
        var deed = BoardDeed()
        for key in keys(Array(places.keys)) { deed.places[key] = places[.box(key)] }
        for (ref, shift) in shifts { if let part = part(of: ref) { deed.shifts[part] = shift } }
        return deed == BoardDeed() ? nil : deed
    }

    private func colored(_ keys: [String], _ color: Color) -> BoardDeed? {
        let others = keys.filter { key in boxes.contains { $0.key == key && $0.color != color } }
        guard !others.isEmpty else { return nil }
        return BoardDeed(colors: Dictionary(others.map { ($0, color) }) { $1 })
    }

    private func added(_ new: BoardSaid.NewBox, key: String) -> BoardDeed {
        let box = Box(
            part: Self.newPart(key), key: key, text: new.text, shape: new.shape,
            color: new.shape == .note ? .sand : nil, place: new.place)
        var deed = BoardDeed(boxes: [box], picked: [.box(key)])
        if let from = keys([new.from].compactMap { $0 }).first {
            deed.arrows = [Arrow(part: Self.newPart("\(from)>\(key)"), from: from, to: key)]
        }
        return deed
    }

    private func joined(_ from: [String], _ to: [String]) -> BoardDeed? {
        guard let from = from.first, let to = to.first, from != to,
            part(of: .arrow(from, to)) == nil
        else { return nil }
        return BoardDeed(arrows: [Arrow(part: Self.newPart("\(from)>\(to)"), from: from, to: to)])
    }

    private func removed(_ refs: [BoardRef]) -> BoardDeed? {
        let there = refs.filter { ref in
            // A group goes with its boxes, and never by itself.
            if case .group = ref { return false }
            return part(of: ref) != nil
        }
        return there.isEmpty ? nil : BoardDeed(removed: Set(there))
    }

    /// The same boxes and drawings a little further, with the arrows among
    /// them. The copies stand in no group.
    private func copied(_ refs: [BoardRef], newKey: () -> String) -> BoardDeed? {
        let step = BoardPoint(x: 24, y: 24)
        var deed = BoardDeed()
        var copies: [String: String] = [:]
        for key in keys(refs) {
            guard let box = boxes.first(where: { $0.key == key }), let place = box.place else {
                continue
            }
            let copy = newKey()
            copies[key] = copy
            deed.boxes.append(
                Box(
                    part: Self.newPart(copy), key: copy, text: box.text, shape: box.shape,
                    color: box.color, place: place.moved(by: step)))
        }
        for arrow in arrows {
            guard let from = copies[arrow.from], let to = copies[arrow.to] else { continue }
            deed.arrows.append(
                Arrow(part: Self.newPart("\(from)>\(to)"), from: from, to: to, text: arrow.text))
        }
        for case .drawing(let name) in refs {
            guard let part = part(of: .drawing(name)),
                let own = drawings.first(where: { $0.part == part })
            else { continue }
            let points = own.points.map { $0 + own.shift + step }
            deed.drawings.append(Drawing(part: Self.newPart(points), points: points))
        }
        deed.picked =
            deed.boxes.map { .box($0.key) } + deed.drawings.map { .drawing($0.part) }
        return deed.picked.isEmpty ? nil : deed
    }

    /// Puts boxes in a line with the same room between them: side by side, or
    /// one below the other when they stand that way already.
    private func linedUp(_ keys: [String]) -> BoardDeed? {
        let placed = boxes.compactMap { box in
            keys.contains(box.key) ? box.place.map { (key: box.key, rect: $0) } : nil
        }
        guard placed.count > 1, let round = BoardRect.round(placed.map(\.rect)) else { return nil }
        let isAcross = round.width >= round.height
        let sorted = placed.sorted {
            isAcross ? $0.rect.left < $1.rect.left : $0.rect.top < $1.rect.top
        }
        var next = isAcross ? round.left : round.top
        var deed = BoardDeed()
        for (key, rect) in sorted {
            let shift =
                isAcross
                ? BoardPoint(x: next - rect.left, y: round.top - rect.top)
                : BoardPoint(x: round.left - rect.left, y: next - rect.top)
            deed.places[key] = rect.moved(by: shift).saved
            next += (isAcross ? rect.width : rect.height) + Self.lineGap
        }
        return deed
    }

    private static let lineGap = 48.0

    private func grouped(_ keys: [String], name: String) -> BoardDeed? {
        guard !keys.isEmpty else { return nil }
        return BoardDeed(grouping: .init(name: name, boxes: Set(keys)))
    }

    /// The name of a new group. A group is found by its name, so no two have
    /// the same.
    private var freeName: String {
        let first = BoardWords.group.text
        let taken = Set(groups.map(\.name))
        guard taken.contains(first) else { return first }
        let next = (2...(taken.count + 2)).first { !taken.contains("\(first) \($0)") } ?? 2
        return "\(first) \(next)"
    }
}

/// What "Copy" holds: the board as it was then, so that it can be pasted also
/// when it was taken out or changed since.
struct BoardClip {
    let board: Board
    let refs: [BoardRef]
}

extension BoardDeed {
    /// The same, with a place for all that has none. "Tidy up" leaves none.
    fileprivate func pinning(_ pins: BoardDeed) -> BoardDeed {
        guard !isTidied else { return self }
        var deed = self
        deed.places.merge(pins.places) { moved, _ in moved }
        deed.shifts.merge(pins.shifts) { moved, _ in moved }
        for key in deed.removed.compactMap(\.boxKey) { deed.places[key] = nil }
        return deed
    }
}

extension BoardRect {
    /// The place as it is saved: to a tenth of a point.
    var saved: BoardRect {
        func tenths(_ number: Double) -> Double { (number * 10).rounded() / 10 }
        let size = (width: tenths(width), height: tenths(height))
        return BoardRect(
            left: tenths(left), top: tenths(top), right: tenths(left) + size.width,
            bottom: tenths(top) + size.height)
    }
}

extension Board {
    /// The words on a thing. Nil for one that isn't on the board.
    func words(on ref: BoardRef) -> String? {
        guard let part = part(of: ref) else { return nil }
        return switch ref {
        case .box: boxes.first { $0.part == part }?.text
        case .arrow: arrows.first { $0.part == part }?.text
        case .group: groups.first { $0.part == part }?.name
        case .drawing: nil
        }
    }

    /// The board with the words you typed on it. A box you took them all from
    /// is gone. One that was drawn without any stays.
    func with(words: [BoardRef: String]) -> Board {
        var board = self
        for (ref, text) in words {
            guard let part = part(of: ref) else { continue }
            for at in board.boxes.indices where board.boxes[at].part == part {
                board.boxes[at].text = text
            }
            for at in board.arrows.indices where board.arrows[at].part == part {
                board.arrows[at].text = text
            }
            for at in board.groups.indices where board.groups[at].part == part {
                board.groups[at].name = text
            }
        }
        return Board(
            title: title, way: way,
            boxes: board.boxes.filter { !$0.text.isEmpty || words[.box($0.key)] == nil },
            groups: board.groups, arrows: board.arrows, drawings: drawings)
    }
}

extension TypedWords {
    /// The change that saves them. `board` is the board as it is saved now.
    /// Nil when what they stand on isn't there.
    func asked(on board: Board) -> ArtifactChangeAsked? {
        guard let part = board.part(of: ref) else { return nil }
        if text.isEmpty, case .box = ref { return ArtifactChangeAsked(kind: .remove, part: part) }
        guard let data = try? JSONEncoder().encode(["text": text]) else { return nil }
        return ArtifactChangeAsked(
            kind: .arrange, part: part, settings: String(decoding: data, as: UTF8.self))
    }
}
