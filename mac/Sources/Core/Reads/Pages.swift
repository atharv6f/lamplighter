// Lists read a page at a time: the first page when the screen opens, the
// next when the owner scrolls near the end, and half a page after
// `too_large`.

import LinkRecords

/// The params of a read that gives a list a page at a time.
public protocol PagedParams: Codable, Sendable {
    /// The same params, asking for the page that starts at the cursor, or the
    /// first page when it is nil.
    func page(_ cursor: Cursor?, limit: Int) -> Self
}

/// One page of a list. `next` is where the next page starts, or nil at the
/// end.
public protocol PagedReturns: Codable, Sendable {
    /// Where the next page starts.
    var next: Cursor? { get }
}

/// The pages of a list a screen holds.
public struct PagedList<Page: Sendable>: Sendable {
    /// The pages, first to last.
    public let pages: [Page]
    /// Whether there is more to read.
    public let more: MorePages

    /// Makes the value, for a fixture or a test.
    public init(pages: [Page], more: MorePages) {
        self.pages = pages
        self.more = more
    }
}

extension PagedList: Equatable where Page: Equatable {}

extension ReadState {
    /// The pages of a list the screen draws only whole: loading until the last
    /// page is read, and failed when any page failed.
    func whole<Page>() -> ReadState<[Page]> where Answer == PagedList<Page> {
        switch self {
        case .notAsked: return .notAsked
        case .loading: return .loading
        case .failed(let failure): return .failed(failure)
        case .loaded(let list):
            switch list.more {
            case .end: return .loaded(list.pages)
            case .ready, .loading: return .loading
            case .failed(let failure): return .failed(failure)
            }
        }
    }
}

/// Whether a list has more pages, and how reading the next one went.
public enum MorePages: Sendable, Equatable {
    /// The last page is held.
    case end
    /// There is more, and nothing is reading it.
    case ready
    /// The next page was asked for.
    case loading
    /// The next page failed. Reading more asks for it again.
    case failed(ReadFailure)
}

extension ReadLoader {
    /// A screen that shows the list has opened. Its first page is read, with
    /// as many records as the service's `limits.page` allows.
    public func openList<Params: PagedParams, Returns: PagedReturns>(
        _ call: Call<Params, Returns>, _ params: Params
    ) async {
        // A list a picture holds is never sent, whether or not it fills the
        // store.
        guard heldAnswerFitting(call, params) == nil else { return }
        await hold(ReadKey(call.row.name, params)) { [weak self] entry in
            await self?.sendFirstPage(call, params, entry)
        }
    }

    /// The pages of a list whose answers the loader keeps.
    public func list<Params: PagedParams, Returns: PagedReturns>(
        _ call: Call<Params, Returns>, _ params: Params
    ) -> ReadState<PagedList<Returns>> {
        if let held = heldAnswer(call, params) {
            return held.listState(as: Returns.self)
        }
        return listState(of: ReadKey(call.row.name, params))
    }

    /// The pages of a list that fills the store. Its records are in the
    /// store.
    public func list<Params: PagedParams, Returns: PagedReturns & StoreFilling>(
        _ call: Call<Params, Returns>, _ params: Params
    ) -> ReadState<PagedList<InTheStore>> {
        if let held = heldAnswerFitting(call, params) {
            return held.storeListState()
        }
        return listState(of: ReadKey(call.row.name, params))
    }

    /// The owner scrolled near the end of the list: its next page is read,
    /// unless the end is held or the next page is on its way.
    public func readMore<Params: PagedParams, Returns: PagedReturns>(
        _ call: Call<Params, Returns>, _ params: Params
    ) async {
        guard let entry = entries[ReadKey(call.row.name, params)], case .loaded = entry.state,
            let cursor = entry.next, entry.more != .loading
        else { return }
        // The list this page belongs to. A first page that lands meanwhile
        // starts a new list, and this page is then dropped.
        let list = entry.applied
        entry.more = .loading
        let answer = await client.read(call, params.page(cursor, limit: entry.limit ?? 1)) {
            [weak self, weak entry] page in
            self?.fill(page)
            guard let entry, entry.applied == list else { return }
            if let mark = (page as? any MarkedAnswer)?.rev, mark != entry.heldMark {
                // The collection moved between the two pages: the list starts
                // again from its first page.
                Task { await entry.send(entry) }
                return
            }
            keep(page, in: entry)
        }
        guard entry.applied == list, let failure = ReadFailure(answer)
        else { return }
        if case .refused(let error) = failure, error.kind == .tooLarge, entry.halve() {
            entry.more = .ready
            await readMore(call, params)
            return
        }
        entry.more = .failed(failure)
    }

    /// Reads a list's next pages until the last one is held or one fails. A
    /// list that starts again meanwhile is read to its end too.
    public func readToTheEnd<Params: PagedParams, Returns: PagedReturns>(
        _ call: Call<Params, Returns>, _ params: Params
    ) async {
        // A picture holds one page and sends nothing, so no next page comes.
        guard heldAnswer(call, params) == nil else { return }
        while case .loaded(let held) = list(call, params), held.more == .ready {
            await readMore(call, params)
        }
    }

    private func sendFirstPage<Params: PagedParams, Returns: PagedReturns>(
        _ call: Call<Params, Returns>, _ params: Params, _ entry: ReadEntry
    ) async {
        let limit = entry.limit ?? store.facts?.hello.limits.page ?? 1
        entry.limit = limit
        let told = entry.toldMark(in: store)
        let number = entry.begin(at: clock.elapsed(), told: told)
        let answer = await client.read(call, params.page(nil, limit: limit)) {
            [weak self, weak entry] page in
            self?.takeFirstPage(page, number, told, entry)
        }
        await settle(answer, number, entry)
    }

    /// A first page starts the list again: the pages after it are dropped,
    /// and are read again as the owner scrolls.
    private func takeFirstPage(
        _ page: some PagedReturns, _ number: Int, _ told: Rev?, _ entry: ReadEntry?
    ) {
        fill(page)
        guard let entry, number > entry.applied else { return }
        entry.applied = number
        entry.triedAgainBySelf = false
        entry.heldMark = (page as? any MarkedAnswer)?.rev ?? told
        entry.pages = []
        keep(page, in: entry)
        // The pages are the answer; the state only says that it came.
        entry.state = .loaded(InTheStore())
        followMark(of: entry)
    }

    /// Applies a page of a list that fills the store, even one whose list
    /// has moved on: the store's own rule keeps the newest record.
    private func fill(_ page: some PagedReturns) {
        (page as? any StoreFilling)?.fill(store)
    }

    private func listState<Page>(of key: ReadKey) -> ReadState<PagedList<Page>> {
        guard let entry = entries[key] else { return .notAsked }
        switch entry.state {
        case .notAsked: return .notAsked
        case .loading: return .loading
        case .failed(let failure): return .failed(failure)
        case .loaded:
            let pages = entry.pages.compactMap { $0 as? Page }
            return .loaded(PagedList(pages: pages, more: entry.more))
        }
    }
}

/// Adds a page to the list an entry holds. A page that fills the store is
/// held as a mark only.
@MainActor private func keep(_ page: some PagedReturns, in entry: ReadEntry) {
    if page is any StoreFilling {
        entry.pages.append(InTheStore())
    } else {
        entry.pages.append(page)
    }
    entry.next = page.next
    entry.more = page.next == nil ? .end : .ready
}
