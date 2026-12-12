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
        ViewLine(route: .sites) { _, _, context in
            AnyView(SitesScreen(context: context))
        },
        ViewLine(route: .repos) { _, _, context in
            AnyView(ReposScreen(context: context))
        },
        ViewLine(route: .repoForm) { route, _, context in
            guard case .repoForm(let name) = route else { return AnyView(NeedsNewerPage()) }
            return AnyView(RepoFormScreen(editing: name, context: context).id(name))
        },
        ViewLine(route: .copies) { _, _, context in
            AnyView(CopiesScreen(context: context))
        },
        ViewLine(route: .copyChanges) { route, _, context in
            guard case .copyChanges(let copy) = route else { return AnyView(NeedsNewerPage()) }
            return AnyView(CopyChangesScreen(copy: copy, context: context).id(copy))
        },
    ]
    /// The views of its part lines.
    @MainActor static let parts: [PartViewLine] = []
}
