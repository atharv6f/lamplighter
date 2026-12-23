// An image opened over the page: whole, with the others of its message to
// step through, and with "Copy" and "Save". It is the picture the model was
// given, so what the owner checks here is what the model saw.

import AppKit
import Core
import Design
import LinkRecords
import SwiftUI
import UniformTypeIdentifiers
import Words

/// The images of one message or step, with the one that is open.
struct OpenedImages: Equatable {
    let images: [MessageImage]
    var index: Int
}

extension EnvironmentValues {
    /// The images open over the page. Setting them opens them. Nil where
    /// nothing around shows them. It is a binding and not a closure, since
    /// SwiftUI can't tell two closures apart and would draw every image again.
    @Entry var openedImages: Binding<OpenedImages?>? = nil
}

extension View {
    /// Lets the images inside open over this view.
    func opensImages(from files: ImageFiles) -> some View {
        modifier(OpensImages(files: files))
    }
}

private struct OpensImages: ViewModifier {
    let files: ImageFiles
    @State private var opened: OpenedImages?

    func body(content: Content) -> some View {
        content
            .environment(\.openedImages, $opened)
            .overlay {
                if let shown = opened {
                    ImageViewer(
                        opened: shown, files: files, show: { opened?.index = $0 },
                        close: { opened = nil })
                }
            }
    }
}

/// The open image on a dimmed page. Escape, or a press beside it, closes it,
/// and the arrow keys step through the others.
struct ImageViewer: View {
    let opened: OpenedImages
    let files: ImageFiles
    let show: (Int) -> Void
    let close: () -> Void
    @Environment(\.displayScale) private var scale
    @State private var drawn: DrawnState = .reading
    /// The image while the save panel is open for it.
    @State private var saved: SavedImage?
    @FocusState private var focused: Bool

    private var image: MessageImage { opened.images[opened.index] }

    var body: some View {
        GeometryReader { space in
            let room = CGSize(
                width: max(space.size.width - 2 * Space.page, 1),
                height: max(space.size.height - 2 * Space.page - Self.headHeight, 1))
            let size = wholeSize(of: image, within: room)
            ZStack {
                Palette.ink.opacity(0.38)
                    .onTapGesture(perform: close)
                    .accessibilityHidden(true)
                VStack(spacing: 0) {
                    head
                    ChatImageFace(drawn: drawn, fills: false)
                        .frame(width: size.width, height: size.height)
                        .accessibilityLabel(Text(verbatim: place.text))
                }
                .frame(width: max(size.width, Self.leastWidth))
                .background(Palette.bg)
                .clipShape(RoundedRectangle(cornerRadius: Radius.card))
            }
        }
        .focusable()
        .focusEffectDisabled()
        .focused($focused)
        .onAppear { focused = true }
        .onExitCommand(perform: close)
        .onKeyPress(.leftArrow) { step(-1) }
        .onKeyPress(.rightArrow) { step(1) }
        .takesTheKeyboardFromTheComposer()
        .task(id: image.blob.id) {
            drawn = .reading
            let longSide = max(image.width, image.height)
            drawn = await drawnImage(image, longSide: longSide, from: files)
        }
        .fileExporter(
            isPresented: Binding(get: { saved != nil }, set: { if !$0 { saved = nil } }),
            document: saved, contentType: kind, defaultFilename: "Image"
        ) { ended in
            if case .failure(let error) = ended { NSAlert(error: error).runModal() }
        }
        .accessibilityAddTraits(.isModal)
    }

    private static let headHeight: CGFloat = 48
    private static let leastWidth: CGFloat = 320

    private var place: AppWords {
        ImageWords.place(opened.index, of: opened.images.count)
    }

    private var head: some View {
        HStack(spacing: Space.inControl) {
            Phrase(place, .itemTitle)
            Spacer(minLength: Space.related)
            if opened.images.count > 1 {
                IconButton(.back, ImageWords.previous) { _ = step(-1) }
                    .disabled(opened.index == 0)
                IconButton(.chev, ImageWords.next) { _ = step(1) }
                    .disabled(opened.index == opened.images.count - 1)
            }
            IconButton(.copy, ImageWords.copy) { Task { await copy() } }
            IconButton(.save, ImageWords.save) { Task { await save() } }
            IconButton(.close, ImageWords.close, action: close)
        }
        .padding(.leading, Space.inCard)
        .padding(.trailing, Space.blocks)
        .frame(height: Self.headHeight)
    }

    private func step(_ by: Int) -> KeyPress.Result {
        let next = opened.index + by
        guard opened.images.indices.contains(next) else { return .ignored }
        show(next)
        return .handled
    }

    private var kind: UTType { UTType(mimeType: image.mediaType) ?? .png }

    private func copy() async {
        guard let data = await files.data(of: image) else { return }
        // Kept off the owner's other devices, as copied words are.
        NSPasteboard.general.prepareForNewContents(with: .currentHostOnly)
        NSPasteboard.general.setData(data, forType: .init(kind.identifier))
    }

    private func save() async {
        guard let data = await files.data(of: image) else { return }
        saved = SavedImage(data: data)
    }
}

/// The open image as the Mac's own save panel writes it, where the owner
/// says.
private struct SavedImage: FileDocument {
    static let readableContentTypes: [UTType] = [.png, .jpeg]
    let data: Data

    init(data: Data) {
        self.data = data
    }

    init(configuration: ReadConfiguration) throws {
        data = configuration.file.regularFileContents ?? Data()
    }

    func fileWrapper(configuration: WriteConfiguration) throws -> FileWrapper {
        FileWrapper(regularFileWithContents: data)
    }
}
