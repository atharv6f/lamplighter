// The rows behind a number on a page a model wrote. The page says which rows a
// number is made from, and the app reads them itself, so the owner sees what
// the sheet holds and not what the page says of it.

import Foundation
import LinkRecords
import Observation

/// The card under a pressed number.
public struct NumberCard: Sendable, Equatable {
    /// What came of the read of its rows.
    public enum Rows: Sendable, Equatable {
        /// They are being read.
        case reading
        /// They couldn't be read, or the sheet has no such table.
        case couldNotRead
        /// The rows.
        case read(PageBehindReturns)
    }

    /// The words that were pressed, as the page shows them.
    public let title: RecordText
    /// Where the pressed place starts, from the page's left edge.
    public let left: Double
    /// Where it ends, from the page's top.
    public let bottom: Double
    /// Its rows.
    public internal(set) var rows = Rows.reading
}

/// The numbers of one page while it is open.
@MainActor @Observable public final class PageNumbers {
    /// The card that is open.
    public private(set) var card: NumberCard?

    @ObservationIgnored private let page: ArtifactId
    @ObservationIgnored private let tab: PartId?
    @ObservationIgnored private let loader: ReadLoader
    /// Tells the newest press from those before it.
    @ObservationIgnored private var presses = 0

    /// The numbers of a page on a source, and the tab it is in.
    public init(_ page: ArtifactId, tab: PartId? = nil, loader: ReadLoader) {
        self.page = page
        self.tab = tab
        self.loader = loader
    }

    /// Takes in what the app's own script in the page says: a number was
    /// pressed, or the owner went on to something else.
    public func hear(_ text: String) async {
        presses += 1
        guard let pressed = try? JSONDecoder().decode(Pressed.self, from: Data(text.utf8)),
            let names = try? JSONDecoder().decode(
                Pressed.Rows.self, from: Data(pressed.behind.utf8))
        else {
            card = nil
            return
        }
        card = NumberCard(
            title: RecordText(SeenWords.shown(pressed.words, most: 80)), left: pressed.left,
            bottom: pressed.bottom)
        let press = presses
        let answer = await loader.readOnce(
            Calls.pageBehind,
            PageBehindParams(
                page: page, tab: tab, table: names.table,
                rows: Array(names.rows.prefix(Self.mostRows))))
        // Another number was pressed meanwhile, or the card was closed.
        guard press == presses else { return }
        card?.rows = if case .answered(let found) = answer { .read(found) } else { .couldNotRead }
    }

    /// The owner closed the card.
    public func close() {
        presses += 1
        card = nil
    }

    /// As many rows as a table of a sheet can have.
    private static let mostRows = 20_000

    private struct Pressed: Decodable {
        struct Rows: Decodable {
            let table: String
            let rows: [String]
        }

        /// What the mark on the page holds.
        let behind: String
        let words: String
        let left: Double
        let bottom: Double
    }
}
