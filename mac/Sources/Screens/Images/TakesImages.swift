// The ways an image gets beside a draft: the "+" in the composer, a paste
// into its field, and a drop anywhere on the page.

import Core
import Design
import LinkRecords
import SwiftUI
import UniformTypeIdentifiers

extension View {
    /// Takes images pasted into a composer inside, or dropped on this view,
    /// for this draft. While the service takes no images both are off.
    func takesImages(_ added: AddedImages?) -> some View {
        modifier(TakesImages(added: added?.offered == true ? added : nil))
    }
}

/// It is there also while it takes none, since a view that came and went as
/// the service does would start the page inside it afresh.
private struct TakesImages: ViewModifier {
    let added: AddedImages?
    @State private var over = false

    func body(content: Content) -> some View {
        content
            .environment(\.composerImagePaste, added.map { imagePaste(into: $0) })
            .environment(\.imageIsOver, over)
            .onDrop(of: added == nil ? [] : [.image], isTargeted: $over) { dropped in
                guard let added else { return false }
                Task { await added.add(await readImages(dropped)) }
                return true
            }
    }
}

extension EnvironmentValues {
    /// Whether an image is dragged over the page now.
    @Entry var imageIsOver = false
}

/// The "+" in a composer, which opens the Mac's own file panel.
struct AddImageButton: View {
    let added: AddedImages?
    @State private var choosing = false

    var body: some View {
        if let added, added.offered {
            IconButton(.plus, ImageWords.add) { choosing = true }
                .fileImporter(
                    isPresented: $choosing, allowedContentTypes: [.image],
                    allowsMultipleSelection: true
                ) { chosen in
                    guard case .success(let files) = chosen else { return }
                    Task { await added.add(await readImages(files)) }
                }
        }
    }
}

/// Over the composer while an image is dragged above the page.
struct DropHere: View {
    @Environment(\.imageIsOver) private var over

    var body: some View {
        if over {
            RoundedRectangle(cornerRadius: Radius.large)
                .fill(Palette.bg)
                .overlay(
                    RoundedRectangle(cornerRadius: Radius.large)
                        .strokeBorder(Palette.teal, lineWidth: 2)
                )
                .overlay {
                    HStack(spacing: Space.related) {
                        IconView(.image, size: .size16)
                        Text(verbatim: ImageWords.drop.text).textStyle(.reading)
                    }
                    .foregroundStyle(Palette.teal)
                }
                .allowsHitTesting(false)
        }
    }
}
