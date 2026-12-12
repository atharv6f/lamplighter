// A view holds the reads it draws from while it is on screen: each is opened
// when the view appears, and closed when it goes or its params change.

import Core
import LinkRecords
import SwiftUI

extension View {
    /// Holds the read while this view is on screen.
    func holdingRead<Params: Equatable, Returns>(
        _ call: Call<Params, Returns>, _ params: Params, in loader: ReadLoader
    ) -> some View {
        task(id: params) { await loader.holdUntilCancelled(call, params) }
    }

    /// Holds the list while this view is on screen.
    func holdingList<Params: PagedParams & Equatable, Returns: PagedReturns>(
        _ call: Call<Params, Returns>, _ params: Params, in loader: ReadLoader
    ) -> some View {
        task(id: params) { await loader.holdListUntilCancelled(call, params) }
    }
}
