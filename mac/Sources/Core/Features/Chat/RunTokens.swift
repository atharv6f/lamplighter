// The tokens of a run: what was sent to the model, how much of that it
// already held in its cache, and what it wrote. A token is a piece of a word;
// one read from the cache costs a fraction of one sent anew.

import LinkRecords
import Words

/// A run's tokens, in words.
public struct RunTokens: Sendable, Equatable {
    /// All that was sent: "36,700".
    public let input: AppWords
    /// How much of the input came from the cache: "94%". Nil when the service
    /// does not say.
    public let fromCache: AppWords?
    /// All that the model wrote.
    public let output: AppWords
}

/// The run's tokens, or nil when no model was called.
func runTokens(_ totals: RunTotals?) -> RunTokens? {
    guard let totals, totals.tokensIn > 0 else { return nil }
    let fromCache = totals.tokensCached.map { cached in
        "\(Int((Double(cached) / Double(totals.tokensIn) * 100).rounded()))%" as AppWords
    }
    return RunTokens(
        input: countWords(totals.tokensIn), fromCache: fromCache,
        output: countWords(totals.tokensOut))
}
