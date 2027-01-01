// The ways an image or a file gets beside a draft: the "+" in the composer, a
// paste into its field, and a drop anywhere on the page.

import Core
import Design
import LinkRecords
import SwiftUI
import UniformTypeIdentifiers

extension View {
    /// Takes images and files pasted into a composer inside, or dropped on
    /// this view, for this draft. While the service takes none both are off.
    func takesFiles(_ added: Attachments?) -> some View {
        modifier(TakesFiles(added: added?.offered == true ? added : nil))
    }
}

/// It is there also while it takes none, since a view that came and went as
/// the service does would start the page inside it afresh.
private struct TakesFiles: ViewModifier {
    let added: Attachments?
    @State private var over = false

    func body(content: Content) -> some View {
        content
            .environment(\.composerFilePaste, added.map { filePaste(into: $0) })
            .environment(\.fileIsOver, over)
            .onDrop(of: added == nil ? [] : [.image, .fileURL], isTargeted: $over) { dropped in
                guard let added else { return false }
                Task { await added.add(await readFiles(dropped)) }
                return true
            }
    }
}

extension EnvironmentValues {
    /// Whether an image or a file is dragged over the page now.
    @Entry var fileIsOver = false
}

/// The "+" in a composer: it adds files, or a chat, a job or a saved fact, and asks
/// which where the service takes both. Files are picked in the Mac's own file
/// panel. Any file can be picked: what one is goes by its bytes, and the
/// service says so when it can't open it.
struct AddButton: View {
    let added: Attachments?
    /// The composer to link things in. Nil when the service takes no links.
    let picking: (any LinkPicking)?
    @State private var choosing = false

    var body: some View {
        if let added, added.offered {
            button
                .fileImporter(
                    isPresented: $choosing, allowedContentTypes: [.data],
                    allowsMultipleSelection: true
                ) { chosen in
                    guard case .success(let files) = chosen else { return }
                    Task { await added.add(await readFiles(files)) }
                }
        } else if picking != nil {
            IconButton(.plus, LinksWords.addLink, action: openLinks)
        }
    }

    @ViewBuilder private var button: some View {
        if picking == nil {
            IconButton(.plus, AttachmentWords.add) { choosing = true }
        } else {
            // The Mac's own menu, as a row's is.
            Menu {
                entries
            } label: {
                IconView(.plus, size: .size16)
                    .foregroundStyle(Palette.ink3)
                    .padding(Space.related)
                    .contentShape(RoundedRectangle(cornerRadius: Radius.small))
            }
            .menuStyle(.button)
            .buttonStyle(.press(.mark(radius: Radius.small)))
            .menuIndicator(.hidden)
            .fixedSize()
            .help(Text(verbatim: LinksWords.add.text))
            .menuForVoiceOver(LinksWords.add) { entries }
        }
    }

    @ViewBuilder private var entries: some View {
        Button(LinksWords.addFiles.text) { choosing = true }
        Button(LinksWords.addLink.text, action: openLinks)
    }

    private func openLinks() {
        picking?.openLinkList()
        typeInTheComposer()
    }
}

/// Over the composer while an image or a file is dragged above the page.
struct DropHere: View {
    @Environment(\.fileIsOver) private var over

    var body: some View {
        if over {
            RoundedRectangle(cornerRadius: Radius.large)
                .fill(Palette.sheet)
                .overlay(
                    RoundedRectangle(cornerRadius: Radius.large)
                        .strokeBorder(Palette.teal, lineWidth: 2)
                )
                .overlay {
                    HStack(spacing: Space.related) {
                        IconView(.page, size: .size16)
                        Text(verbatim: AttachmentWords.drop.text).textStyle(.reading)
                    }
                    .foregroundStyle(Palette.teal)
                }
                .allowsHitTesting(false)
        }
    }
}
