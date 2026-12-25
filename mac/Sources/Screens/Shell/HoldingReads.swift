// A view holds the reads it draws from while it is on screen: each is opened
// when the view appears, and closed when it goes or its params change.

import Core
import LinkRecords
import SwiftUI

/// How many pages are held of a list whose next one is to be read or on its
/// way, or nil.
private func pagesSoFar<Page>(_ list: ReadState<PagedList<Page>>) -> Int? {
    guard case .loaded(let held) = list else { return nil }
    switch held.more {
    case .ready, .loading: return held.pages.count
    case .end, .failed: return nil
    }
}

extension View {
    /// Holds the read while this view is on screen.
    func holdingRead<Params: Equatable, Returns>(
        _ call: Call<Params, Returns>, _ params: Params, in loader: ReadLoader
    ) -> some View {
        task(id: params) { await loader.holdUntilCancelled(call, params) }
    }

    /// Holds the chat's timeline while this view is on screen.
    func holdingChat(_ session: SessionId, in loader: ReadLoader) -> some View {
        task(id: session) { await loader.holdChatUntilCancelled(session) }
    }

    /// Holds the list while this view is on screen.
    func holdingList<Params: PagedParams & Equatable, Returns: PagedReturns>(
        _ call: Call<Params, Returns>, _ params: Params, in loader: ReadLoader
    ) -> some View {
        task(id: params) { await loader.holdListUntilCancelled(call, params) }
    }

    /// Holds the list while this view is on screen, with every page of it.
    func holdingWholeList<Params: PagedParams & Equatable, Returns: PagedReturns>(
        _ call: Call<Params, Returns>, _ params: Params, in loader: ReadLoader
    ) -> some View {
        holdingList(call, params, in: loader)
            // The pages held while there are more to read. It moves when a page
            // lands, and when a change starts the list again from its first.
            .task(id: pagesSoFar(loader.list(call, params))) {
                await loader.readToTheEnd(call, params)
            }
    }
}
