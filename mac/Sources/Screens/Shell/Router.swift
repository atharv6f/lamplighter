// The router: draws the route the shell shows now, through the gate. A route
// the gate refuses is drawn as the page that says why it cannot be shown,
// with the side menu as usual around it.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The page of the route shown now.
struct Router: View {
    let context: ScreenContext
    let lines: RouteLines
    let views: [ViewLine]
    /// The routes that count as built. The app passes those of its view
    /// lines; a picture passes every route, so the side menu in a saved
    /// picture does not change on the day another area's views merge.
    let built: Set<RouteName>

    var body: some View {
        let route = context.navigation.current
        let listed = context.source.store.facts.map { Set($0.hello.capabilities) }
        let offered = listed ?? []
        if let (line, parts) = Self.drawing(
            route.name, lines: lines, views: views, offered: offered, built: built)
        {
            line.draw(route, parts, context).environment(\.pageFoot, pageBox(route))
                // What other areas draw in a chat, for the answer over a box.
                .environment(\.chatParts, chatParts(offered: offered))
        } else if let why = Self.why(
            route.name, lines: lines, views: views, listed: listed, built: built)
        {
            NeedsNewerPage(why: why, context: context)
        } else {
            // The band over the page says that Lamplighter is starting.
            Color.clear
        }
    }

    /// The message box at the page's foot, for a page with none of its own.
    private func pageBox(_ route: Route) -> PageFoot? {
        guard let prompt = pageBoxPrompt(route) else { return nil }
        let folder: FolderId? = if case .folder(let folder) = route { folder } else { nil }
        return PageFoot(id: PageBoxKey(route: route, source: ObjectIdentifier(context.source))) {
            ListPageChatBox(prompt, page: BoxPage(route), in: folder, context: context)
        }
    }

    private func chatParts(offered: Set<String>) -> [PartLine] {
        Self.drawing(.chat, lines: lines, views: views, offered: offered, built: built)?.1 ?? []
    }

    /// The view line that draws the route, with the parts the gate plugged
    /// in, or nil when the gate refuses the route or no view line draws it.
    static func drawing(
        _ route: RouteName, lines: RouteLines, views: [ViewLine], offered: Set<String>,
        built: Set<RouteName>
    ) -> (ViewLine, [PartLine])? {
        guard case .opens(let parts) = gate(route, lines: lines, offered: offered, built: built),
            let line = views.first(where: { $0.route == route })
        else { return nil }
        return (line, parts)
    }

    /// Why the route is not drawn. A route counted as built that no view
    /// line draws, as in a picture, is one this build has no page for. Nil
    /// while it is not known: a service that has not answered yet has `listed`
    /// nothing, and isn't an older one for it.
    static func why(
        _ route: RouteName, lines: RouteLines, views: [ViewLine], listed: Set<String>?,
        built: Set<RouteName>
    ) -> RouteShut? {
        let drawn = built.filter { name in views.contains { $0.route == name } }
        let why = whyShut(route, lines: lines, built: drawn)
        return why == .notOfferedHere && listed == nil ? nil : why
    }
}

/// What makes a page's box another one: a box keeps what was typed in it, and
/// sends through the source it was made for.
private struct PageBoxKey: Hashable {
    let route: Route
    let source: ObjectIdentifier
}

/// In place of a route this service or this build cannot draw: which of
/// the two is older, what that means, and the way on. A service older than
/// the app, or an app older than its service, is updated from here when the
/// page's source may run the update; otherwise the page names the command. A
/// view line handed a route it does not draw, which the gate never does, says
/// this build has no page for it.
struct NeedsNewerPage: View {
    let why: RouteShut
    /// What the update is run with. None where a view line was handed a
    /// route it does not draw.
    let context: ScreenContext?
    @State private var update: SettingsStepPress?

    /// The page for a route the gate shut, drawn from this context.
    init(why: RouteShut, context: ScreenContext) {
        self.why = why
        self.context = context
        _update = State(
            initialValue: context.update
                ?? SettingsStepPress(
                    .serviceUpdate, steps: context.steps, from: context.stepSource))
    }

    /// The page for a route this build has no page for.
    init() {
        why = .notInThisApp
        context = nil
    }

    var body: some View {
        PlacePage(NeedsNewerWords.title(why)) {
            Phrase(reason, .lead)
            wayOn
        }
        .reopens(onNewAppOf: control, context)
        .onDisappear { update?.cancel() }
    }

    private var isInstalled: Bool { context?.services.installed != nil }

    private var reason: AppWords {
        isInstalled && why == .notOfferedHere
            ? NeedsNewerWords.anotherVersionRuns : NeedsNewerWords.reason(why)
    }

    private var control: SettingsStepControl {
        guard let update, let context else { return .leftOut }
        return update.control(context.state)
    }

    /// The update and its card where this source may run it, else the
    /// command to type.
    @ViewBuilder private var wayOn: some View {
        if let update, let context, case .drawn(let stage) = control {
            SettingsStepButton(
                words: NeedsNewerWords.update, kind: .line, stage: stage, ask: { update.ask() })
            SettingsStepAfter(
                stage: stage,
                words: .update(stage),
                confirm: { await update.confirm() }, cancel: { update.cancel() }
            )
            if control.newAppIsIn {
                UpdateReopen(context: context)
            }
        } else {
            // An installed app and its service are of one version, and opening the
            // app puts a service of another in order.
            Phrase(
                isInstalled ? NeedsNewerWords.openAgain : NeedsNewerWords.typeTheUpdate, .note)
        }
    }
}

/// The words of the page in place of a route that cannot be drawn.
enum NeedsNewerWords {
    /// The page's title.
    static func title(_ why: RouteShut) -> AppWords {
        switch why {
        case .notInThisApp: "This needs a newer Lamplighter app"
        case .notOfferedHere: "Lamplighter on this Mac is older than this app"
        }
    }

    /// What that means for the page.
    static func reason(_ why: RouteShut) -> AppWords {
        switch why {
        case .notInThisApp:
            "This app has no page for this yet. The rest of the app works as before."
        case .notOfferedHere:
            "The Lamplighter service running on this Mac does not have this part yet."
                + " Updating it fetches the newest code and starts it again. Your chats,"
                + " jobs and settings stay as they are."
        }
    }

    /// What `notOfferedHere` means for an app that holds its own service.
    static let anotherVersionRuns: AppWords =
        "The part of Lamplighter that works in the background is from another version."
        + " Your chats, jobs and settings stay as they are."
    /// The control that updates Lamplighter.
    static let update: AppWords = "Update Lamplighter"
    /// Where the page's source may not run the update.
    static let typeTheUpdate: AppWords =
        "To update it, run lamplighter service update in Terminal, in your Lamplighter folder."
    /// The same, for an app that holds its own service.
    static let openAgain: AppWords =
        "To put it in order, quit Lamplighter and open it again."
}
