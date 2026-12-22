// The tokens of a run: what was sent to the model, how much of that it
// already held in its cache, and what it wrote. A token is a piece of a word;
// one read from the cache costs a fraction of one sent anew.

import LinkRecords
import Words

/// A run's tokens, in words and as a share.
public struct RunTokens: Sendable, Equatable {
    /// All that was sent: "36,700".
    public let input: AppWords
    /// How the input splits. Nil when the service does not say.
    public let cache: CacheSplit?
    /// All that the model wrote.
    public let output: AppWords
}

/// How much of a run's input was read from the cache.
public struct CacheSplit: Sendable, Equatable {
    /// The share read from the cache, from 0 to 1.
    public let share: Double
    /// The tokens read from the cache.
    public let cached: AppWords
    /// Their part of the input: "94%".
    public let cachedPercent: AppWords
    /// The tokens sent anew.
    public let notCached: AppWords
    /// Their part of the input.
    public let notCachedPercent: AppWords
}

/// The run's tokens, or nil when no model was called.
func runTokens(_ totals: RunTotals?) -> RunTokens? {
    guard let totals, totals.tokensIn > 0 else { return nil }
    let split = totals.tokensCached.map { cached in
        let share = Double(cached) / Double(totals.tokensIn)
        let percent = Int((share * 100).rounded())
        return CacheSplit(
            share: share, cached: countWords(cached), cachedPercent: "\(percent)%",
            notCached: countWords(totals.tokensIn - cached),
            notCachedPercent: "\(100 - percent)%")
    }
    return RunTokens(
        input: countWords(totals.tokensIn), cache: split, output: countWords(totals.tokensOut))
}
