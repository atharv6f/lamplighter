// What was typed into a document and is left when its page closes. The page
// can't work it out any more, so it is done here, on what the page last said.

import LinkRecords

/// What is left to save of the typing in a closed page.
enum DocumentLeft {
    /// The typing with the ids the new parts got, in place of the page's own
    /// names for them.
    static func named(_ typed: [DocumentTyped], _ names: [String], _ ids: [String])
        -> [DocumentTyped]
    {
        let given = Dictionary(zip(names, ids)) { first, _ in first }
        return typed.map { each in
            each.with(
                part: each.part.map { given[$0] ?? $0 }, like: each.like.map { given[$0] ?? $0 })
        }
    }

    /// A save that failed and what was typed after it, as one.
    static func together(_ first: DocumentSaid, then: [DocumentTyped]) -> [DocumentTyped] {
        var all: [DocumentTyped?] = first.typed
        let added = first.typed.indices.filter { first.typed[$0].kind == .add }
        // By the page's name for it, where in the first one each new part is.
        let places = Dictionary(zip(first.names, added)) { first, _ in first }
        for each in then {
            if let place = each.part.flatMap({ places[$0] }), each.kind != .add {
                // A new part got other words, or was deleted again.
                if each.kind != .tick { all[place] = all[place]?.with(runs: each.runs ?? []) }
            } else if each.kind == .add {
                // One after a new part goes where that one goes, which is
                // right after it.
                let before = each.part.flatMap { places[$0] }.map { first.typed[$0] }
                let like = each.like.flatMap { places[$0] }.map { first.typed[$0] }
                all.append(
                    each.with(
                        part: before == nil ? each.part : before?.part,
                        like: like == nil ? each.like : like?.like))
            } else {
                // Taken out without moving the others, whose places are known.
                for at in all.indices where all[at]?.isSamePlace(as: each) == true { all[at] = nil }
                all.append(each)
            }
        }
        return all.compactMap(\.self).filter { $0.kind != .add || $0.runs?.isEmpty == false }
    }

    /// The words alone, as new parts beside the ones they were typed into.
    static func beside(_ typed: [DocumentTyped], in parts: Set<String>) -> [DocumentTyped] {
        typed.compactMap { each in
            guard each.kind == .write || each.kind == .add, let runs = each.runs, !runs.isEmpty
            else { return nil }
            return DocumentTyped(
                kind: .add, part: each.part.flatMap { parts.contains($0) ? $0 : nil }, runs: runs)
        }
    }
}

extension DocumentTyped {
    fileprivate func with(part: String?, like: String?) -> DocumentTyped {
        DocumentTyped(
            kind: kind, part: part, runs: runs, row: row, column: column, like: like, done: done)
    }

    fileprivate func with(runs: [DocumentRun]) -> DocumentTyped {
        DocumentTyped(
            kind: kind, part: part, runs: runs, row: row, column: column, like: like, done: done)
    }

    fileprivate func isSamePlace(as other: DocumentTyped) -> Bool {
        kind == other.kind && part == other.part && row == other.row && column == other.column
    }
}
