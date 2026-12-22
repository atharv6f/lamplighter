// One image of a chat, drawn from the very file the model was given. It is
// opened no larger than it is drawn, away from the screen's own work, so a
// chat full of photos scrolls as one of words does.

import Core
import Design
import Foundation
import ImageIO
import LinkRecords
import SwiftUI
import Words

/// An image that can be pressed to open it.
struct ChatImage: View {
    let image: MessageImage
    /// How it fills its frame: cropped to it in a row of squares, or whole.
    let fills: Bool
    /// Its frame's size.
    let size: CGSize
    let radius: CGFloat
    let files: ImageFiles
    let open: () -> Void
    @Environment(\.displayScale) private var scale
    @State private var drawn: DrawnState = .reading

    var body: some View {
        Button(action: open) {
            ChatImageFace(drawn: drawn, fills: fills)
                .frame(width: size.width, height: size.height)
                .background(Palette.fill)
                .clipShape(RoundedRectangle(cornerRadius: radius))
                .overlay(
                    RoundedRectangle(cornerRadius: radius).strokeBorder(Palette.line))
        }
        .buttonStyle(.plain)
        .accessibilityLabel(Text(verbatim: ImageWords.open.text))
        .task(id: image.blob.id) {
            drawn = await drawnImage(image, longSide: longSide, from: files)
        }
    }

    /// The pixels its longer side needs so its frame is filled sharply.
    private var longSide: Int {
        let width = CGFloat(max(image.width, 1)), height = CGFloat(max(image.height, 1))
        let across = size.width / width, down = size.height / height
        let part = fills ? max(across, down) : min(across, down)
        return Int((max(width, height) * min(part * scale, 1)).rounded(.up))
    }
}

/// Where an image's drawing is.
enum DrawnState {
    case reading
    case drawn(CGImage)
    case failed
}

/// The image itself, or a mark while it is read and when it can't be.
struct ChatImageFace: View {
    let drawn: DrawnState
    let fills: Bool

    var body: some View {
        switch drawn {
        case .reading:
            Color.clear
        case .drawn(let image):
            Image(decorative: image, scale: 1)
                .resizable()
                .interpolation(.high)
                .aspectRatio(contentMode: fills ? .fill : .fit)
        case .failed:
            VStack(spacing: Space.related) {
                IconView(.warning, size: .size16).foregroundStyle(Palette.ink3)
            }
            .accessibilityElement()
            .accessibilityLabel(Text(verbatim: ImageWords.notRead.text))
            .help(Text(verbatim: ImageWords.notRead.text))
        }
    }
}

/// Reads and opens an image, its longer side at most this many pixels.
@MainActor func drawnImage(_ image: MessageImage, longSide: Int, from files: ImageFiles) async
    -> DrawnState
{
    guard let data = await files.data(of: image),
        let opened = await opened(data, longSide: longSide)
    else { return .failed }
    return .drawn(opened)
}

@concurrent private func opened(_ data: Data, longSide: Int) async -> CGImage? {
    guard let source = CGImageSourceCreateWithData(data as CFData, nil) else { return nil }
    return CGImageSourceCreateThumbnailAtIndex(
        source, 0,
        [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceShouldCacheImmediately: true,
            kCGImageSourceThumbnailMaxPixelSize: max(longSide, 1),
        ] as CFDictionary)
}

/// The size an image is drawn at whole inside a box, never over its own size
/// on a screen that shows two pixels for each point.
func wholeSize(of image: MessageImage, within box: CGSize) -> CGSize {
    let width = CGFloat(max(image.width, 1)), height = CGFloat(max(image.height, 1))
    let part = min(box.width / width, box.height / height, 1)
    return CGSize(width: (width * part).rounded(), height: (height * part).rounded())
}
