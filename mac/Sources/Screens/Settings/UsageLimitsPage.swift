// The limits on a day and on one run. Each shows as it stands, and a press
// opens its field in place. What a change comes back with stands under the
// limit that was changed.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The limits' page.
struct UsageLimitsPage: View {
    let context: ScreenContext
    @State private var presses: SetUsagePresses

    /// The route's view line.
    static let line = ViewLine(route: .settingsUsageLimits) { _, _, context in
        AnyView(UsageLimitsPage(context: context).id(ObjectIdentifier(context.source)))
    }

    init(context: ScreenContext) {
        self.context = context
        _presses = State(initialValue: SetUsagePresses(acts: context.acts))
    }

    var body: some View {
        let loader = context.source.loader
        let state = usageLimitsState(
            loader.state(Calls.usageLimits, UsageLimitsParams()),
            models: loader.state(Calls.modelList, ModelListParams()),
            change: context.state.maySend(
                Calls.usageSetLimits.row, offered: context.source.store.facts))
        PlacePage(
            SetUsageWords.limits, width: .settings,
            back: { SettingsBack(page: .usageLimits, navigation: context.navigation) },
            content: {
                switch state {
                case .loading: EmptyView()
                case .couldNotRead:
                    SettingsNotRead {
                        Task { await loader.tryAgain(Calls.usageLimits, UsageLimitsParams()) }
                    }
                case .read(let read):
                    group(SetUsageWords.dayLimits, read.day, read)
                    group(SetUsageWords.runLimits, read.run, read)
                    if case .disabled(let state) = read.change {
                        Phrase(state.controlsOffWords, .note)
                    }
                }
            }
        )
        .holdingRead(Calls.usageLimits, UsageLimitsParams(), in: loader)
        .onDisappear { presses.limits?.leave() }
    }

    private func group(
        _ label: AppWords, _ rows: [SetUsageLimitRow], _ read: UsageLimitsRead
    ) -> some View {
        SettingsGroup(label) {
            ForEach(rows, id: \.limit) { row in
                UsageLimitRow(row: row, read: read, presses: presses, zone: context.zone)
            }
        }
    }
}

/// One limit: its name and its value, or its field while it is changed. What
/// is typed is sent on Return, or when the owner goes on to something else,
/// as in macOS's own settings.
private struct UsageLimitRow: View {
    let row: SetUsageLimitRow
    let read: UsageLimitsRead
    let presses: SetUsagePresses
    let zone: DrawingZone
    @State private var typed = ""
    @State private var isOpen = false
    @State private var notAValue = false
    @FocusState private var typing: Bool

    var body: some View {
        SettingsRow(
            title: { Phrase(SetUsageWords.name(row.limit), .settingName) },
            detail: {
                if notAValue { Phrase(SetUsageWords.notAValue(row.limit), .note) }
                if presses.pressedLast == row.limit, let control = presses.limits {
                    SettingsActAfter(control: control, zone: zone) { await control.confirm() }
                }
            },
            control: { if isOpen { field } else { value } })
    }

    private var value: some View {
        Button {
            typed = row.shown
            isOpen = true
        } label: {
            HStack(spacing: Space.related) {
                Phrase(row.words, .settingValue)
                IconView(.edit, size: .size13).foregroundStyle(Palette.ink3)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.press(.link))
        .disabled(!read.change.sends)
        // The row's name alone doesn't say which "Spend" this is.
        .accessibilityLabel(Text(verbatim: SetUsageWords.nameSaid(row.limit).text))
        .accessibilityValue(Text(verbatim: row.words.text))
    }

    private var field: some View {
        HStack(spacing: Space.related) {
            TextField(text: $typed, prompt: Text(verbatim: SetUsageWords.noLimit.text)) {
                Text(verbatim: SetUsageWords.nameSaid(row.limit).text)
            }
            // A plain field on the Mac does not take its name from the label
            // view, so VoiceOver would call every one of these "No limit".
            .accessibilityLabel(Text(verbatim: SetUsageWords.nameSaid(row.limit).text))
            .fieldLook()
            .frame(width: 96)
            .multilineTextAlignment(.trailing)
            .takesTheKeysAsItOpens()
            .focused($typing)
            .onChange(of: typed) { notAValue = false }
            .onChange(of: typing) { if !typing { finish() } }
            .onSubmit { finish() }
            .onExitCommand { close() }
            if let unit = SetUsageWords.unit(row.limit) { Phrase(unit, .settingValue) }
        }
    }

    /// Sends what was typed, or leaves the field open when it is no value.
    private func finish() {
        // Return closes the field, and it then loses the keys too.
        guard isOpen else { return }
        let value: Int?
        switch SetUsageTyped(typed, for: row.limit) {
        case .noLimit: value = nil
        case .value(let typed): value = typed
        case .notAValue:
            notAValue = true
            return
        }
        close()
        guard value != row.value else { return }
        Task { await presses.set(row.limit, to: value, over: read) }
    }

    private func close() {
        isOpen = false
        notAValue = false
    }
}
