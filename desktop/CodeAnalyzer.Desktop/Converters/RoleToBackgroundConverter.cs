using System;
using System.Globalization;
using Avalonia.Data.Converters;
using Avalonia.Media;

namespace CodeAnalyzer.Desktop.Converters;

/// <summary>Chat bubble fill: user messages get a tinted accent background, assistant/system stay neutral.</summary>
public sealed class RoleToBackgroundConverter : IValueConverter
{
    public static readonly RoleToBackgroundConverter Instance = new();

    private static readonly IBrush UserBrush = new SolidColorBrush(Color.Parse("#2A4A8A"));
    private static readonly IBrush AssistantBrush = new SolidColorBrush(Color.Parse("#232323"));

    public object Convert(object? value, Type targetType, object? parameter, CultureInfo culture) =>
        value as string == "user" ? UserBrush : AssistantBrush;

    public object ConvertBack(object? value, Type targetType, object? parameter, CultureInfo culture) =>
        throw new NotSupportedException();
}
