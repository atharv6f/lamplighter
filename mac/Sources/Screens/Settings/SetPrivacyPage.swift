// The privacy page: the switch that keeps all work on this Mac, whether what
// can't be undone needs a finger, and what was sent from this Mac today, by
// where it went.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The privacy page.
struct SetPrivacyPage: View {
    let context: ScreenContext
    @State private var keepSwitch: KeepHereSwitch

    /// The route's view line.
    static let line = ViewLine(route: .settingsPrivacy) { _, _, context in
        AnyView(SetPrivacyPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        // The main source's switch is the app's, shared with the menu bar's
        // panel and the switch's own page; another source's is made here.
        _keepSwitch = State(
            initialValue: context.keepHere
                ?? KeepHereSwitch(acts: context.acts, loader: context.source.loader))
    }

    var body: some View {
        let loader = context.source.loader
        let today = privacyLeftParams(.today, kind: nil, now: context.now(), zone: context.zone)
        let state = setPrivacyState(
            today: loader.list(Calls.privacyLeft, today),
            keepHere: loader.state(Calls.privacyKeepHere, PrivacyKeepHereParams()),
            keys: context.source.store.enrolledKeys)
        PlacePage(SetPrivacyWords.title, width: .settings) {
            SettingsGroup {
                if let offline = state.offline { offlineRow(offline) }
                if let on = state.needsTouchID, context.opens(.settings(.signedConfirmation)) {
                    // A key takes several steps to set up and to remove, so
                    // the switch opens their page and moves once they are done.
                    SettingsSwitchRow(name: SetPrivacyWords.touchID, isOn: on) { _ in
                        context.navigation.open(.settings(.signedConfirmation))
                    }
                }
            }
            if let control = keepSwitch.control {
                KeepHereAfter(keepSwitch: keepSwitch, control: control, zone: context.zone)
            }
            SettingsGroup(SetPrivacyWords.sentToday) {
                switch state.today {
                case .loading: EmptyView()
                case .couldNotRead:
                    SettingsNotRead {
                        Task { await loader.tryAgain(Calls.privacyLeft, today) }
                    }
                case .went([]): SettingsRow(SetPrivacyWords.nothing)
                case .went(let rows):
                    ForEach(rows, id: \.place) { SetPrivacyPlaceRow(row: $0) }
                }
            }
            SettingsGroup {
                link(SetPrivacyWords.allDays, to: .privacyLeft)
                link(SetPrivacyWords.savedKeys, to: .secrets)
                link(ProtectionsWords.title, to: .protections)
            }
        }
        .holdingList(Calls.privacyLeft, today, in: loader)
        .holdingRead(Calls.privacyKeepHere, PrivacyKeepHereParams(), in: loader)
    }

    /// Switched on, it is sent. Switched off, it opens its own page, which
    /// shows what would go on.
    private func offlineRow(_ offline: SetPrivacyOffline) -> some View {
        SettingsSwitchRow(
            name: SetPrivacyWords.offline, detail: offline.detail, isOn: offline.on
        ) { on in
            Task { await keepSwitch.switchedAway(to: on) { context.navigation.open($0) } }
        }
        .disabled(keepSwitch.control?.state.isAtAnEnd != true)
    }

    /// A row that opens a page, drawn while the page opens.
    @ViewBuilder private func link(_ name: AppWords, to page: SettingsPage) -> some View {
        if context.opens(.settings(page)) {
            SettingsLinkRow(name) { context.navigation.open(.settings(page)) }
        }
    }
}

/// One place something was sent to today: its icon, its name and how much.
private struct SetPrivacyPlaceRow: View {
    let row: SetPrivacyRow

    var body: some View {
        SettingsRow(
            title: {
                HStack(spacing: Space.blocks) {
                    IconView(icon, size: .size18).foregroundStyle(Palette.ink3)
                    SettingsShown(SetPrivacyWords.name(row.place), role: .settingName)
                }
            },
            control: { Phrase(row.howMuch, .settingValue) }
        )
        .accessibilityElement(children: .combine)
    }

    private var icon: Icon {
        switch row.place {
        case .model: .response
        case .websites: .web
        case .account(let server):
            switch AccountIcon(ofAccount: server) {
            case .mail: .mail
            case .calendar: .calendar
            case .page: .page
            case .messages: .messages
            case .github: .code
            case .other: .other
            }
        case .phone: .talk
        case .heartbeat: .clock
        case .push: .code
        case .other: .sendOut
        }
    }
}
