namespace CodeAnalyzer.Desktop.Models;

/// <summary>
/// What Graphify should be pointed at when building a graph — matches the
/// Files / Database / Files + Database selector in phases.md Phase 1.
/// </summary>
public enum SourceScope
{
    Files,
    Database,
    FilesAndDatabase,
}
