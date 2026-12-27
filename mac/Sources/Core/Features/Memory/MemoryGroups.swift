// The facts in use under their headings: what each is about, in a fixed order,
// or the day it was made, newest first. A fact about the owner's work, or about
// where something is, goes under the folder its chat is in, when it is in one.

import Foundation
import LinkRecords
import Words

/// The facts in use, ready to be put under headings.
struct MemoryGrouping {
    let facts: [Fact]
    /// The facts to be looked at again.
    let lookAgain: Set<MemoryId>
    /// The facts the owner forgot on the page that shows them.
    var forgotten: Set<MemoryId> = []
    let now: Date
    let zone: DrawingZone

    /// The facts under their headings, newest first in each.
    @MainActor func groups(by order: MemoryOrder, store: Store) -> [MemoryGroup] {
        switch order {
        case .subject:
            let folders = store.folders.values.sorted { $0.name < $1.name }
                .map { MemoryHeading.folder($0.id, RecordText($0.name)) }
            // Always in the same order, so a new fact moves no heading.
            return grouped(in: aboutTheOwner + folders + aboutTheRest) { subject($0, store) }
        case .date:
            let day = { MemoryHeading.words(MemoryDays.heading($0, now: now, in: zone)) }
            var headings: [MemoryHeading] = []
            for fact in newestFirst {
                let heading = day(fact.createdAt.date)
                if headings.last != heading { headings.append(heading) }
            }
            return grouped(in: headings) { day($0.createdAt.date) }
        }
    }

    /// The facts, newest first.
    var newestFirst: [Fact] {
        facts.sorted { $0.createdAt.date > $1.createdAt.date }
    }

    private func grouped(
        in headings: [MemoryHeading], under heading: (Fact) -> MemoryHeading
    ) -> [MemoryGroup] {
        let facts = Dictionary(grouping: newestFirst, by: heading)
        return headings.compactMap { heading in
            facts[heading].map { MemoryGroup(heading: heading, rows: $0.map(row)) }
        }
    }

    /// One fact as a row.
    func row(_ fact: Fact) -> MemoryRow {
        let note: AppWords? =
            if lookAgain.contains(fact.id) {
                MemoryWords.looksAgain
            } else {
                fact.private ? MemoryWords.privateFact : nil
            }
        return MemoryRow(
            id: fact.id, text: fact.text, note: note,
            day: MemoryDays.short(fact.createdAt.date, now: now, in: zone),
            isForgotten: forgotten.contains(fact.id))
    }
}

private let aboutTheOwner = [words(for: .user), words(for: .feedback)]
private let aboutTheRest = [
    words(for: .project), words(for: .reference), MemoryHeading.words(MemoryWords.otherSubject),
]

@MainActor private func subject(_ fact: Fact, _ store: Store) -> MemoryHeading {
    let kind = words(for: fact.memoryType)
    // What the owner is like holds everywhere, whichever chat it was said in.
    if aboutTheOwner.contains(kind) { return kind }
    let folder = fact.session.flatMap { store.sessions[$0]?.folder }.flatMap { store.folders[$0] }
    return folder.map { .folder($0.id, RecordText($0.name)) } ?? kind
}

/// A kind this app does not know yet goes under "Other".
private func words(for kind: MemoryType) -> MemoryHeading {
    guard case .words(let words) = MemoryWords.memoryType.shown(kind) else {
        return .words(MemoryWords.otherSubject)
    }
    return .words(words)
}
