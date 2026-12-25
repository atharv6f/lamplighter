// The words of images in a chat.

import Words

/// The words of images in a chat.
public enum ImageWords {
    /// Opens an image in a chat.
    public static let open: AppWords = "Open image"
    /// An image in a chat that could not be loaded.
    public static let notRead: AppWords = "Can't load image"
    /// Copies the open image.
    public static let copy: AppWords = "Copy"
    /// Saves the open image to a file.
    public static let save: AppWords = "Save"
    /// Closes the open image.
    public static let close: AppWords = "Close"
    /// Goes to the image before the open one.
    public static let previous: AppWords = "Previous image"
    /// Goes to the image after the open one.
    public static let next: AppWords = "Next image"

    /// Which of a message's images is open: "2 of 3", or "Image" for one.
    public static func place(_ index: Int, of count: Int) -> AppWords {
        count > 1 ? "\(countWords(index + 1)) of \(countWords(count))" : "Image"
    }
}
