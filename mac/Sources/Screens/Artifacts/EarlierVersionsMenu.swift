// The button in an artifact's head that opens the list of its earlier
// versions, and the three dots beside it, which hold
// Rename and Delete.

import Core
import Design
import LinkRecords
import SwiftUI
import Words

/// The button and the menu of an artifact's earlier versions.
struct EarlierVersionsMenu: View {
    let versions: EarlierVersions
    let context: ScreenContext
    @State private var open: Bool

    /// The most rows drawn at their own height, and the height of a longer
    /// list, which scrolls: both fit in a small window.
    private static let mostRows = 6
    private static let longHeight: CGFloat = 380

    init(versions: EarlierVersions, context: ScreenContext) {
        self.versions = versions
        self.context = context
        _open = State(initialValue: context.local["artifact.versions_open"] == .bool(true))
    }

    var body: some View {
        IconButton(.history, VersionWords.earlierVersions) { open.toggle() }
            .overlay(alignment: .topTrailing) {
                if open {
                    menu.fixedSize().offset(y: 40)
                        .holdingRead(
                            Calls.artifactVersions, versions.read, in: context.source.loader)
                }
            }
    }

    private var menu: some View {
        PageMenu(close: { open = false }) {
            MenuHeading(VersionWords.earlierVersions)
            switch versions.list(now: context.now(), in: context.zone) {
            // It takes a moment, and the heading says what comes.
            case .reading: EmptyView()
            case .couldNotRead:
                VStack(alignment: .leading, spacing: Space.related) {
                    Phrase(VersionWords.couldNotRead, .note)
                    TextLink(ReadWords.tryAgain, icon: .tryAgain) {
                        Task { await versions.tryAgain() }
                    }
                }
                .padding(.horizontal, Space.blocks)
                .padding(.bottom, Space.related)
            case .listed(let rows):
                if rows.count > Self.mostRows {
                    ScrollView { entries(rows) }.frame(height: Self.longHeight)
                } else {
                    entries(rows)
                }
            }
        }
    }

    private func entries(_ rows: [VersionRow]) -> some View {
        VStack(alignment: .leading, spacing: Space.inControl) {
            ForEach(rows) { row in
                VersionEntry(row: row) {
                    open = false
                    versions.show(row)
                }
            }
        }
    }
}

/// One version in the menu: when, and under it what was done.
private struct VersionEntry: View {
    let row: VersionRow
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: Space.related) {
                VStack(alignment: .leading, spacing: 0) {
                    Text(verbatim: row.title.text)
                        .textStyle(.body)
                        .foregroundStyle(Palette.ink)
                    Text(did)
                        .textStyle(.small)
                        .foregroundStyle(Palette.ink3)
                        .lineLimit(2)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                if row.isShown {
                    IconView(.check, size: .size14).foregroundStyle(Palette.ink)
                }
            }
            .padding(.vertical, Space.related)
            .padding(.horizontal, Space.blocks)
            .contentShape(RoundedRectangle(cornerRadius: Radius.small))
        }
        .buttonStyle(.press(.row))
        .accessibilityAddTraits(row.isShown ? .isSelected : [])
        .menuChoice(action: action)
    }

    /// The app's words, then the changed ones, marked when they came from
    /// outside.
    private var did: AttributedString {
        let words = AttributedString(row.did.text)
        guard let line = row.line else { return words }
        return words + AttributedString(" ")
            + MarkedTextView.rowLine(line, outsideLabel: ShellWords.fromOutside)
    }
}

/// The three dots over an artifact. They hold what is seldom wanted.
struct ArtifactMoreMenu: View {
    let artifact: Artifact
    let rename: ArtifactRename
    let context: ScreenContext
    @State private var open = false

    var body: some View {
        if context.canDelete(by: Calls.artifactDelete) {
            IconButton(.more, DeletingWords.more) { open.toggle() }
                .overlay(alignment: .topTrailing) {
                    if open {
                        PageMenu(close: { open = false }) {
                            MenuEntry(ChatsInOrderWords.rename) {
                                open = false
                                rename.begin(from: artifact.title)
                            }
                            MenuEntry(DeletingWords.delete) {
                                open = false
                                context.askToDelete(artifact: artifact)
                            }
                        }
                        .fixedSize()
                        .offset(y: 40)
                    }
                }
        }
    }
}
