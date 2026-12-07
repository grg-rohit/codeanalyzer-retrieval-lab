using System;
using System.Linq;

namespace CodeAnalyzer.Research.Retrieval;

/// <summary>Parses a small tool language, never shell commands or arbitrary prose.</summary>
public static class ToolActionParser
{
    public static string Unquote(string text)
    {
        text = text.Trim();
        return text.Length >= 2 && text[0] == text[^1] && text[0] is '\'' or '"' or '`'
            ? text[1..^1] : text;
    }

    public static (string Raw, string Verb, string Args)? Parse(string reply, bool allowEscalate)
    {
        var lines = reply.Split('\n').Select(x => x.Trim())
            .Where(x => x.Length > 0 && !x.StartsWith("```", StringComparison.Ordinal)).ToArray();
        // Explicit ACTION remains supported amid prose. A bare command is accepted
        // only when it is the entire non-fence response.
        var explicitLines = lines.Where(x => x.StartsWith("ACTION:", StringComparison.OrdinalIgnoreCase)).ToArray();
        if (explicitLines.Length > 1) return null;
        if (explicitLines.Length == 0 && lines.Length != 1) return null;
        var text = explicitLines.Length == 1 ? explicitLines[0][7..].Trim() : Unquote(lines[0]);
        var space = text.IndexOfAny([' ', '\t']);
        if (space < 0) return null;
        var verb = text[..space].ToLowerInvariant();
        if (verb is not ("grep" or "glob" or "read") && !(allowEscalate && verb == "escalate")) return null;
        var args = text[(space + 1)..].Trim();
        if (args.Length == 0 || args.Contains("&&") || args.Contains("||") || args.Contains(';') || args.Contains('|')) return null;
        return (text, verb, args);
    }

    public static string SearchPattern(string args)
    {
        args = args.Trim();
        // Existing searches are case insensitive. Accept conventional leading
        // grep flags, but do not interpret shell operators or scope arguments.
        while (args.StartsWith('-'))
        {
            var end = args.IndexOf(' ');
            if (end < 0 || !args[1..end].All(c => char.IsLetter(c) || c == '-')) break;
            args = args[(end + 1)..].TrimStart();
        }
        return Unquote(args);
    }
}
