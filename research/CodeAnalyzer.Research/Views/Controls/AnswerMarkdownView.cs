using System;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Input.Platform;
using Avalonia.Media;
using Markdig;
using Markdig.Syntax;
using Markdig.Syntax.Inlines;
using Markdig.Extensions.Tables;

namespace CodeAnalyzer.Research.Views.Controls;

/// <summary>Native, selectable Markdown. HTML and remote images are never executed.</summary>
public sealed class AnswerMarkdownView : ContentControl
{
    public static readonly StyledProperty<string?> MarkdownProperty = AvaloniaProperty.Register<AnswerMarkdownView, string?>(nameof(Markdown));
    public string? Markdown { get => GetValue(MarkdownProperty); set => SetValue(MarkdownProperty, value); }
    protected override void OnPropertyChanged(AvaloniaPropertyChangedEventArgs change)
    {
        base.OnPropertyChanged(change);
        if (change.Property == MarkdownProperty) Render();
    }
    private void Render()
    {
        var panel = new StackPanel { Spacing = 10 };
        try { RenderBlocks(Markdig.Markdown.Parse(Markdown ?? string.Empty, new MarkdownPipelineBuilder().UsePipeTables().Build()), panel); }
        catch { panel.Children.Clear(); panel.Children.Add(Text(Markdown ?? string.Empty)); }
        Content = panel;
    }
    private static SelectableTextBlock Text(string value) => new() { Text = value, TextWrapping = TextWrapping.Wrap, FontSize = 15 };
    private void RenderBlocks(ContainerBlock blocks, StackPanel panel)
    {
        foreach (var block in blocks)
        {
            if (block is Table table)
            {
                var grid = new Grid { ColumnSpacing = 12, RowSpacing = 8 };
                for (var r = 0; r < table.Count; r++)
                {
                    grid.RowDefinitions.Add(new RowDefinition(GridLength.Auto));
                    if (table[r] is not TableRow row) continue;
                    for (var c = 0; c < row.Count; c++)
                    {
                        if (grid.ColumnDefinitions.Count <= c) grid.ColumnDefinitions.Add(new ColumnDefinition(new GridLength(1, GridUnitType.Star)));
                        var cell = new StackPanel { Spacing = 4 };
                        if (row[c] is ContainerBlock contents) RenderBlocks(contents, cell);
                        Grid.SetColumn(cell, c); Grid.SetRow(cell, r); grid.Children.Add(cell);
                    }
                }
                panel.Children.Add(grid);
            }
            else if (block is CodeBlock code)
            {
                var value = code.Lines.ToString();
                var body = new StackPanel { Spacing = 8 };
                var copy = new Button { Content = "Copy code", HorizontalAlignment = Avalonia.Layout.HorizontalAlignment.Right };
                copy.Click += async (_, _) => { if (TopLevel.GetTopLevel(this)?.Clipboard is { } clipboard) await clipboard.SetTextAsync(value); };
                body.Children.Add(copy);
                body.Children.Add(new ScrollViewer { HorizontalScrollBarVisibility = Avalonia.Controls.Primitives.ScrollBarVisibility.Auto, Content = new SelectableTextBlock { Text = value, TextWrapping = TextWrapping.NoWrap, FontFamily = new FontFamily("Consolas"), FontSize = 13 } });
                panel.Children.Add(new Border { Padding = new Thickness(12), CornerRadius = new CornerRadius(6), Background = Brush.Parse("#101318"), Child = body });
            }
            else if (block is LeafBlock leaf && leaf.Inline is not null)
            {
                var text = Text(string.Empty);
                Append(leaf.Inline, text.Inlines!);
                if (block is HeadingBlock heading) { text.FontSize = heading.Level <= 2 ? 20 : 17; text.FontWeight = FontWeight.SemiBold; }
                panel.Children.Add(text);
            }
            else if (block is ListBlock list)
            {
                var number = 1;
                foreach (var item in list)
                {
                    var row = new Grid { ColumnDefinitions = new ColumnDefinitions("Auto,*"), ColumnSpacing = 8 };
                    row.Children.Add(Text(list.IsOrdered ? $"{number++}." : "•"));
                    var nested = new StackPanel { Spacing = 6 }; Grid.SetColumn(nested, 1);
                    if (item is ContainerBlock container) RenderBlocks(container, nested);
                    row.Children.Add(nested); panel.Children.Add(row);
                }
            }
            else if (block is ContainerBlock container)
            {
                var nested = new StackPanel { Spacing = 8, Margin = new Thickness(12, 0, 0, 0) }; RenderBlocks(container, nested); panel.Children.Add(nested);
            }
        }
    }
    private static void Append(ContainerInline container, Avalonia.Controls.Documents.InlineCollection target)
    {
        foreach (var inline in container)
        {
            switch (inline)
            {
                case LiteralInline literal: target.Add(new Avalonia.Controls.Documents.Run(literal.Content.ToString())); break;
                case CodeInline code: target.Add(new Avalonia.Controls.Documents.Run(code.Content) { FontFamily = new FontFamily("Consolas") }); break;
                case LineBreakInline: target.Add(new Avalonia.Controls.Documents.Run("\n")); break;
                case EmphasisInline emphasis:
                    var span = new Avalonia.Controls.Documents.Span();
                    if (emphasis.DelimiterCount >= 2) span.FontWeight = FontWeight.Bold; else span.FontStyle = FontStyle.Italic;
                    Append(emphasis, span.Inlines); target.Add(span); break;
                case LinkInline link:
                    Append(link, target);
                    if (!link.IsImage && !string.IsNullOrEmpty(link.Url)) target.Add(new Avalonia.Controls.Documents.Run($" ({link.Url})"));
                    break;
                case HtmlInline html: target.Add(new Avalonia.Controls.Documents.Run(html.Tag)); break;
                case ContainerInline nested: Append(nested, target); break;
            }
        }
    }
}
