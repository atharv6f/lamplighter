// An artifact on a page of its own: the chat it was made in is deleted, so
// there is none to stand beside.

import Core
import Design
import LinkRecords
import SwiftUI

/// The view line of an artifact with no chat.
enum ArtifactPage {
    @MainActor static let line = ViewLine(route: .artifactAlone) { route, parts, context in
        guard case .artifactAlone(let artifact) = route else { return AnyView(EmptyView()) }
        return AnyView(
            ArtifactPanel(
                artifact: artifact, comments: ChatComments(ofNoChat: context.source.loader),
                context: context, chat: nil,
                end: .close {
                    if context.navigation.canGoBack {
                        context.navigation.back()
                    } else {
                        context.navigation.openTop(.home)
                    }
                }
            )
            .needs(width: ArtifactPanel.leastWidth)
            // A send's question is drawn here too.
            .environment(\.chatParts, parts)
            // Another artifact, or another source, starts afresh.
            .id(ArtifactPageKey(artifact: artifact, source: ObjectIdentifier(context.source))))
    }
}

/// What tells two such pages apart.
private struct ArtifactPageKey: Hashable {
    let artifact: ArtifactId
    let source: ObjectIdentifier
}
