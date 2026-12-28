// The images of a message or of a step's result, in the chat: one drawn
// whole, several as a row of squares.

import Core
import Design
import LinkRecords
import SwiftUI

/// The images, the first one first.
struct MessageImages: View {
    let images: [MessageImage]
    /// The most room one image alone takes.
    let box: CGSize
    /// The side the images stand at: the owner's are at the end of the line.
    var side: HorizontalEdge = .leading
    let files: ImageFiles
    @Environment(\.openedImages) private var openedImages

    private static let square = CGSize(width: 144, height: 144)

    var body: some View {
        if images.count == 1, let only = images.first {
            image(only, at: 0, fills: false, size: wholeSize(of: only, within: box))
        } else {
            FlowRow(spacing: Space.related, packedTo: side) {
                ForEach(Array(images.enumerated()), id: \.offset) { index, image in
                    self.image(image, at: index, fills: true, size: Self.square)
                }
            }
        }
    }

    private func image(_ image: MessageImage, at index: Int, fills: Bool, size: CGSize)
        -> some View
    {
        ChatImage(image: image, fills: fills, size: size, radius: Radius.large, files: files) {
            openedImages?.wrappedValue = OpenedImages(images: images, index: index)
        }
    }
}
