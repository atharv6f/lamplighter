// The connections area's view lines: the view of each of its route lines, and of
// each of its part lines.

import Core
import SwiftUI

/// The connections area's view lines.
enum ConnectionsViews {
    /// Its view lines. A page that names one thing gets a new identity for
    /// each, so its own state starts again when it opens another's.
    @MainActor static let lines = [
        ViewLine(route: .connections) { _, _, context in
            AnyView(ConnectionsScreen(context: context))
        },
        ViewLine(route: .connector) { route, _, context in
            guard case .connector(let server) = route else { return AnyView(NeedsNewerPage()) }
            return AnyView(ConnectorScreen(server: server, context: context).id(server))
        },
        ViewLine(route: .addAccount) { route, _, context in
            guard case .addAccount(let service) = route else { return AnyView(NeedsNewerPage()) }
            return AnyView(
                AddAccountScreen(service: service, context: context).id(service ?? ""))
        },
        ViewLine(route: .copyChanges) { route, _, context in
            guard case .copyChanges(let copy) = route else { return AnyView(NeedsNewerPage()) }
            return AnyView(CopyChangesScreen(copy: copy, context: context).id(copy))
        },
        ViewLine(route: .sentAndChanged) { _, _, context in
            AnyView(SentScreen(context: context).id(ObjectIdentifier(context.source)))
        },
        ViewLine(route: .sentOne) { route, _, context in
            guard case .sentOne(let effect) = route else { return AnyView(NeedsNewerPage()) }
            return AnyView(SentOneScreen(effect: effect, context: context).id(effect))
        },
    ]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}
