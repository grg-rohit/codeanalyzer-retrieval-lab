using System;
using System.Globalization;
using Avalonia.Data.Converters;

namespace CodeAnalyzer.Desktop.Converters;

/// <summary>
/// Binds a collection's Count to visibility toggles (e.g. an empty-state
/// greeting vs. the message list). True when Count &gt; 0 — pass
/// ConverterParameter="invert" for the opposite (true when Count == 0).
/// </summary>
public sealed class CountToBoolConverter : IValueConverter
{
    public static readonly CountToBoolConverter Instance = new();

    public object? Convert(object? value, Type targetType, object? parameter, CultureInfo culture)
    {
        var hasItems = value is int count && count > 0;
        var invert = string.Equals(parameter as string, "invert", StringComparison.OrdinalIgnoreCase);
        return invert ? !hasItems : hasItems;
    }

    public object? ConvertBack(object? value, Type targetType, object? parameter, CultureInfo culture) =>
        throw new NotSupportedException();
}
