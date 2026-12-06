using System;
using System.Globalization;
using Avalonia.Data.Converters;
using Avalonia.Media;

namespace CodeAnalyzer.Research.Presentation;

public sealed class MetricValueConverter : IValueConverter
{
    public object Convert(object? value, Type targetType, object? parameter, CultureInfo culture) =>
        value is double number && double.IsFinite(number) ? number.ToString("F2", culture) : "N/A";
    public object ConvertBack(object? value, Type type, object? parameter, CultureInfo culture) => throw new NotSupportedException();
}

public sealed class MethodBrushConverter : IValueConverter
{
    public object Convert(object? value, Type targetType, object? parameter, CultureInfo culture) => Brush.Parse(value?.ToString() switch
    {
        "Graph" => "#A78BFA", "Vector" => "#60A5FA", "Direct" => "#E9A45B", "Vector+Graph (Agentic)" => "#36B98B", _ => "#50B9CC",
    });
    public object ConvertBack(object? value, Type type, object? parameter, CultureInfo culture) => throw new NotSupportedException();
}
