using System;
using System.Globalization;
using Avalonia.Data.Converters;
using Avalonia.Layout;

namespace CodeAnalyzer.Desktop.Converters;

/// <summary>Chat bubble alignment: user messages sit right, everything else (assistant/system) sits left.</summary>
public sealed class RoleToAlignmentConverter : IValueConverter
{
    public static readonly RoleToAlignmentConverter Instance = new();

    public object Convert(object? value, Type targetType, object? parameter, CultureInfo culture) =>
        value as string == "user" ? HorizontalAlignment.Right : HorizontalAlignment.Left;

    public object ConvertBack(object? value, Type targetType, object? parameter, CultureInfo culture) =>
        throw new NotSupportedException();
}
