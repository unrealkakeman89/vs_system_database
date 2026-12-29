// Finds which art file a printed card used, and how the publisher cropped it.
// Used by match_art.ps1.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;

public class ArtMatch
{
    public string File;
    public double Score;            // 1 = identical picture, about 0 = unrelated
    public bool Named;              // the file name agrees with the card name
    public double Rank { get { return Score + (Named ? 0.1 : 0); } }
    public double X, Y, W, H;       // where the scan's Inner area sits, in art pixels
    public double Right = 0.93;     // where that area ends; less on two-team cards
}

public static class MatchArt
{
    // Part of a card scan that is art on every frame, as fractions of the scan.
    // Kept clear of the curved edges.
    public static readonly double[] Inner = { 0.17, 0.14, 0.93, 0.595 };
    static double Aspect(double right) { return (right - Inner[0]) * 448 / ((Inner[3] - Inner[1]) * 648); }

    // Summed-area tables, so the average of any rectangle costs four reads.
    // Channels: blue, green, red, then the strength of vertical and horizontal
    // edges. Edges survive the recoloring some art went through before printing.
    class Table
    {
        public int W, H; public double Scale; double[][] sum = new double[5][];
        static readonly int[][] Color = { new[] { 0, 1, 2 }, new[] { 3, 4 } };

        public Table(string path, int maxSide)
        {
            using (var src = new Bitmap(path))
            {
                Scale = Math.Min(1.0, (double)maxSide / Math.Max(src.Width, src.Height));
                W = Math.Max(3, (int)(src.Width * Scale)); H = Math.Max(3, (int)(src.Height * Scale));
                byte[] raw; int stride;
                using (var bmp = Resize(src, new RectangleF(0, 0, src.Width, src.Height), W, H))
                {
                    var d = bmp.LockBits(new Rectangle(0, 0, W, H), ImageLockMode.ReadOnly, PixelFormat.Format24bppRgb);
                    stride = d.Stride; raw = new byte[stride * H];
                    System.Runtime.InteropServices.Marshal.Copy(d.Scan0, raw, 0, raw.Length);
                    bmp.UnlockBits(d);
                }
                Func<int, int, double> gray = (x, y) =>
                {
                    int i = Clamp(y, H - 1) * stride + Clamp(x, W - 1) * 3;
                    return raw[i] + raw[i + 1] + raw[i + 2];
                };
                for (int c = 0; c < 5; c++)
                {
                    var s = sum[c] = new double[(W + 1) * (H + 1)];
                    for (int y = 0; y < H; y++)
                    {
                        double row = 0;
                        for (int x = 0; x < W; x++)
                        {
                            row += c < 3 ? raw[y * stride + x * 3 + c]
                                 : c == 3 ? Math.Sqrt(Math.Abs(gray(x + 1, y) - gray(x - 1, y)))
                                 : Math.Sqrt(Math.Abs(gray(x, y + 1) - gray(x, y - 1)));
                            s[(y + 1) * (W + 1) + x + 1] = s[y * (W + 1) + x + 1] + row;
                        }
                    }
                }
            }
        }

        // Grid averages over the window: a color half and an edge half, each
        // normalized so the dot product of two results is their mean correlation.
        // The rough version adds the channels of each half together.
        public float[] Sample(double x, double y, double w, double h, int cols, int rows, bool rough = false)
        {
            int n = cols * rows; var v = new float[n * (rough ? 2 : 5)]; int at = 0;
            var xs = new int[cols * 2];
            for (int c = 0; c < cols; c++)
            {
                xs[c * 2] = Clamp((int)(x + w * c / cols), W - 1);
                xs[c * 2 + 1] = Math.Max(xs[c * 2] + 1, Clamp((int)(x + w * (c + 1) / cols), W));
            }
            foreach (var half in Color)
            {
                int start = at;
                for (int r = 0; r < rows; r++)
                {
                    int y0 = Clamp((int)(y + h * r / rows), H - 1), y1 = Math.Max(y0 + 1, Clamp((int)(y + h * (r + 1) / rows), H));
                    int a = y0 * (W + 1), b = y1 * (W + 1);
                    for (int c = 0; c < cols; c++)
                    {
                        int x0 = xs[c * 2], x1 = xs[c * 2 + 1]; double area = (x1 - x0) * (y1 - y0);
                        foreach (int k in half)
                        {
                            var s = sum[k];
                            v[at] += (float)((s[b + x1] - s[b + x0] - s[a + x1] + s[a + x0]) / area);
                            if (!rough) at++;
                        }
                        if (rough) at++;
                    }
                }
                double mean = 0, norm = 1e-6;
                for (int i = start; i < at; i++) mean += v[i];
                mean /= at - start;
                for (int i = start; i < at; i++) norm += (v[i] - mean) * (v[i] - mean);
                norm = Math.Sqrt(norm * 2);
                for (int i = start; i < at; i++) v[i] = (float)((v[i] - mean) / norm);
            }
            return v;
        }

        static int Clamp(int v, int max) { return v < 0 ? 0 : v > max ? max : v; }
    }

    static string Letters(string text)
    {
        return new string(text.ToLowerInvariant().Where(c => c >= 'a' && c <= 'z').ToArray());
    }

    // "RoyHarper_zps518b2aa1.jpg" agrees with "Roy Harper - Arsenal, Sharpshooter".
    static bool NameAgrees(string file, string card)
    {
        string stem = System.IO.Path.GetFileNameWithoutExtension(file);
        int photobucket = stem.IndexOf("_zps"); if (photobucket > 0) stem = stem.Substring(0, photobucket);
        string f = Letters(stem);
        return f.Length >= 4 && (Letters(card).Contains(f)
            || card.Split(new[] { ',', '-' }).Select(Letters).Any(part => part.Length >= 5 && f.Contains(part)));
    }

    static double Dot(float[] a, float[] b)
    {
        var sum = System.Numerics.Vector<float>.Zero; int n = System.Numerics.Vector<float>.Count, i = 0;
        for (; i <= a.Length - n; i += n) sum += new System.Numerics.Vector<float>(a, i) * new System.Numerics.Vector<float>(b, i);
        double t = System.Numerics.Vector.Dot(sum, System.Numerics.Vector<float>.One);
        for (; i < a.Length; i++) t += a[i] * b[i];
        return t;
    }

    static Bitmap Resize(Image src, RectangleF from, int w, int h, ColorMatrix colors = null)
    {
        var bmp = new Bitmap(w, h, PixelFormat.Format24bppRgb);
        using (var g = Graphics.FromImage(bmp)) using (var ia = new ImageAttributes())
        {
            g.InterpolationMode = InterpolationMode.HighQualityBicubic; g.PixelOffsetMode = PixelOffsetMode.HighQuality;
            ia.SetWrapMode(WrapMode.TileFlipXY);
            if (colors != null) ia.SetColorMatrix(colors);
            g.DrawImage(src, new[] { new PointF(0, 0), new PointF(w, 0), new PointF(0, h) }, from, GraphicsUnit.Pixel, ia);
        }
        return bmp;
    }

    const int CoarseC = 14, CoarseR = 12, FineC = 40, FineR = 35;

    // For every scan, the best few art files, best first. rights says where each
    // scan's picture ends, as a fraction of the scan's width.
    public static List<ArtMatch>[] Find(string[] scans, string[] names, string[] art, int keep, List<string> unreadable, double[] rights = null)
    {
        int n = scans.Length;
        if (rights == null) rights = Enumerable.Repeat(Inner[2], n).ToArray();
        var shapes = Enumerable.Range(0, n).GroupBy(i => rights[i]).Select(g => new { Aspect = Aspect(g.Key), Cards = g.ToArray() }).ToArray();
        var coarse = new float[n][]; var fine = new float[n][];
        Parallel.For(0, n, i =>
        {
            var t = new Table(scans[i], 300);
            double x = Inner[0] * t.W, y = Inner[1] * t.H, w = (rights[i] - Inner[0]) * t.W, h = (Inner[3] - Inner[1]) * t.H;
            coarse[i] = t.Sample(x, y, w, h, CoarseC, CoarseR, true);
            fine[i] = t.Sample(x, y, w, h, FineC, FineR);
        });

        var found = new List<ArtMatch>[n];
        for (int i = 0; i < n; i++) found[i] = new List<ArtMatch>();
        Parallel.ForEach(art, file =>
        {
            Table t;
            try { t = new Table(file, 256); }
            catch { lock (unreadable) unreadable.Add(file); return; }
            var best = new ArtMatch[n];
            foreach (var shape in shapes)
            for (double w = Math.Min(t.W, t.H * shape.Aspect), full = w; w > full * 0.35; w *= 0.92)
            {
                double h = w / shape.Aspect; int nx = Steps(t.W - w, w * 0.06), ny = Steps(t.H - h, h * 0.06);
                for (int iy = 0; iy <= ny; iy++) for (int ix = 0; ix <= nx; ix++)
                {
                    double x = nx == 0 ? 0 : (t.W - w) * ix / nx, y = ny == 0 ? 0 : (t.H - h) * iy / ny;
                    var v = t.Sample(x, y, w, h, CoarseC, CoarseR, true);
                    foreach (int i in shape.Cards)
                    {
                        double s = Dot(v, coarse[i]);
                        if (best[i] != null && s <= best[i].Score) continue;
                        if (best[i] == null) best[i] = new ArtMatch { File = file, Named = NameAgrees(file, names[i]), Right = rights[i] };
                        best[i].Score = s; best[i].X = x; best[i].Y = y; best[i].W = w; best[i].H = h;
                    }
                }
            }
            for (int i = 0; i < n; i++)
            {
                var m = best[i]; m.X /= t.Scale; m.Y /= t.Scale; m.W /= t.Scale; m.H /= t.Scale;
                lock (found[i])
                {
                    found[i].Add(m);
                    if (found[i].Count > 60) found[i] = Shortlist(found[i]);
                }
            }
        });

        Parallel.For(0, n, i =>
        {
            var top = Shortlist(found[i]);
            foreach (var m in top) Refine(m, fine[i]);
            // Among copies of the same picture, prefer the one with more pixels.
            found[i] = top.OrderByDescending(q => Math.Round(q.Rank * 50)).ThenByDescending(q => q.W)
                          .ThenBy(q => q.File, StringComparer.Ordinal).Take(keep).ToList();
        });
        return found;
    }

    static List<ArtMatch> Shortlist(List<ArtMatch> all)
    {
        var order = all.OrderByDescending(q => q.Score).ThenBy(q => q.File, StringComparer.Ordinal).ToList();
        return order.Take(12).Union(order.Where(q => q.Named).Take(10)).ToList();
    }

    static int Steps(double room, double step) { return room < 1 ? 0 : (int)Math.Ceiling(room / step); }

    // Nudge the window until the colors line up as well as they can.
    static void Refine(ArtMatch m, float[] target)
    {
        var t = new Table(m.File, 1024);
        double[] p = { m.X * t.Scale, m.Y * t.Scale, m.W * t.Scale, m.H * t.Scale };
        double best = Dot(t.Sample(p[0], p[1], p[2], p[3], FineC, FineR), target);
        for (double step = 0.05; step > 0.002; step /= 2)
        {
            for (bool improved = true; improved;)
            {
                improved = false;
                for (int move = 0; move < 12; move++)
                {
                    var q = (double[])p.Clone(); double d = (move % 2 == 0 ? step : -step);
                    double dw = d * p[2], dh = d * p[3];
                    switch (move / 2)
                    {
                        case 0: q[0] += dw; break;
                        case 1: q[1] += dh; break;
                        case 2: q[2] += dw; break;
                        case 3: q[3] += dh; break;
                        case 4: q[0] -= dw / 2; q[1] -= dh / 2; q[2] += dw; q[3] += dh; break;
                        default: q[0] += dw; q[2] -= dw; break;
                    }
                    if (q[0] < 0 || q[1] < 0 || q[0] + q[2] > t.W || q[1] + q[3] > t.H || q[2] < 20 || q[3] < 20) continue;
                    double shape = q[2] / q[3] / Aspect(m.Right);
                    if (shape < 0.88 || shape > 1.14) continue;
                    double s = Dot(t.Sample(q[0], q[1], q[2], q[3], FineC, FineR), target);
                    if (s > best + 1e-5) { best = s; p = q; improved = true; }
                }
            }
        }
        m.Score = best; m.X = p[0] / t.Scale; m.Y = p[1] / t.Scale; m.W = p[2] / t.Scale; m.H = p[3] / t.Scale;
    }

    // Finished sets often hold art squeezed to fit another template's box.
    public static void Stretch(string file, double aspect, string save)
    {
        using (var src = new Bitmap(file))
        using (var wide = Resize(src, new RectangleF(0, 0, src.Width, src.Height), (int)(src.Height * aspect), src.Height))
            wide.Save(save, ImageFormat.Png);
    }

    // Average and spread of blue, green and red over part of a picture.
    static double[] ColorStats(string file, RectangleF area)
    {
        const int Side = 64;
        using (var src = new Bitmap(file))
        using (var bmp = Resize(src, area, Side, Side))
        {
            var d = bmp.LockBits(new Rectangle(0, 0, Side, Side), ImageLockMode.ReadOnly, PixelFormat.Format24bppRgb);
            var raw = new byte[d.Stride * Side];
            System.Runtime.InteropServices.Marshal.Copy(d.Scan0, raw, 0, raw.Length);
            bmp.UnlockBits(d);
            var stats = new double[6];
            for (int c = 0; c < 3; c++)
            {
                double sum = 0, squares = 0;
                for (int y = 0; y < Side; y++) for (int x = 0; x < Side; x++)
                {
                    double v = raw[y * d.Stride + x * 3 + c] / 255.0; sum += v; squares += v * v;
                }
                double mean = sum / (Side * Side);
                stats[c] = mean; stats[c + 3] = Math.Sqrt(Math.Max(0, squares / (Side * Side) - mean * mean));
            }
            return stats;
        }
    }

    // Where the picture sits in one kind of card's scans, as fractions: left, top,
    // right, bottom. The frame is the same on every card and the art is not, so
    // the picture is where brightness varies from card to card.
    public static double[] Window(string[] scans, bool twoTeams = false)
    {
        const int W = 343, H = 480;
        var mean = new double[W * H]; var sum = new double[W * H];
        int n = 0;
        foreach (var file in scans)
            using (var full = new Bitmap(file))
            using (var small = new Bitmap(full, W, H))
            {
                var data = small.LockBits(new Rectangle(0, 0, W, H), ImageLockMode.ReadOnly, PixelFormat.Format24bppRgb);
                var px = new byte[data.Stride * H];
                Marshal.Copy(data.Scan0, px, 0, px.Length);
                small.UnlockBits(data);
                n++;
                for (int y = 0; y < H; y++)
                    for (int x = 0; x < W; x++)
                    {
                        int i = y * data.Stride + x * 3, k = y * W + x;
                        double light = .11 * px[i] + .59 * px[i + 1] + .3 * px[i + 2], step = light - mean[k];
                        mean[k] += step / n; sum[k] += step * (light - mean[k]);
                    }
            }
        Func<int, double> row = y => Enumerable.Range(130, 120).Average(x => Math.Sqrt(sum[y * W + x] / n));
        Func<int, double> col = x => Enumerable.Range(170, 30).Average(y => Math.Sqrt(sum[y * W + x] / n));
        // The edge is always near the template's box, so start a little inside that
        // and walk out until brightness varies clearly less than in the art beside it.
        Func<Func<int, double>, int, int, int> edge = (at, from, dir) =>
        {
            double art = Enumerable.Range(0, 20).Average(k => at(from - k * dir));
            int i = from;
            for (int step = 0; step < 28 && (at(i + dir) + at(i + 2 * dir)) / 2 >= .8 * art; step++) i += dir;
            return i;
        };
        return new[] { (double)edge(col, 69, -1) / W, (double)edge(row, 86, -1) / H,
                       (edge(col, twoTeams ? 262 : 305, 1) + 1.0) / W, (edge(row, 268, 1) + 1.0) / H };
    }

    // Some scans are the bare card, without its black border. This adds one, so the
    // places measured on the other scans fit these too. Returns the file to use.
    public static string WithBorder(string scan, string save)
    {
        using (var src = new Bitmap(scan))
        {
            if ((double)src.Width / src.Height > 0.705) return scan;
            if (System.IO.File.Exists(save)) return save;
            double scale = 960.0 / src.Height; const int Edge = 37;
            int w = (int)Math.Round(src.Width * scale), h = 960;
            using (var card = Resize(src, new RectangleF(0, 0, src.Width, src.Height), w, h))
            using (var all = new Bitmap(w + 2 * Edge, h + 2 * Edge, PixelFormat.Format24bppRgb))
            using (var g = Graphics.FromImage(all))
            {
                g.Clear(Color.Black); g.DrawImage(card, new Rectangle(Edge, Edge, w, h));
                all.Save(save, ImageFormat.Png);
            }
            return save;
        }
    }

    // Gray values of a whole picture, scaled to w x h.
    static float[] Grays(Bitmap picture, int w, int h)
    {
        using (var small = Resize(picture, new RectangleF(0, 0, picture.Width, picture.Height), w, h))
        {
            var data = small.LockBits(new Rectangle(0, 0, w, h), ImageLockMode.ReadOnly, PixelFormat.Format24bppRgb);
            var bytes = new byte[data.Stride * h]; Marshal.Copy(data.Scan0, bytes, 0, bytes.Length);
            var gray = new float[w * h];
            for (int y = 0; y < h; y++) for (int x = 0; x < w; x++)
            {
                int i = y * data.Stride + x * 3;
                gray[y * w + x] = 0.11f * bytes[i] + 0.59f * bytes[i + 1] + 0.3f * bytes[i + 2];
            }
            small.UnlockBits(data);
            return gray;
        }
    }

    // How alike the guide and the scan are when the scan is read through the map m:
    // guide (u, v) lies at scan (m0 + m1 u + m2 v, m3 + m4 u + m5 v), all as fractions.
    static double Alike(float[] guide, float[] scan, int w, int h, double[] m)
    {
        double sa = 0, sb = 0, aa = 0, bb = 0, ab = 0; int n = 0;
        for (int y = 1; y < h - 1; y++) for (int x = 1; x < w - 1; x++)
        {
            double u = (x + 0.5) / w, v = (y + 0.5) / h;
            double px = (m[0] + m[1] * u + m[2] * v) * w - 0.5, py = (m[3] + m[4] * u + m[5] * v) * h - 0.5;
            if (px < 0 || py < 0 || px >= w - 1 || py >= h - 1) continue;
            int x0 = (int)px, y0 = (int)py; double fx = px - x0, fy = py - y0; int i = y0 * w + x0;
            double b = (scan[i] * (1 - fx) + scan[i + 1] * fx) * (1 - fy) + (scan[i + w] * (1 - fx) + scan[i + w + 1] * fx) * fy;
            double a = guide[y * w + x];
            sa += a; sb += b; aa += a * a; bb += b * b; ab += a * b; n++;
        }
        if (n < 0.85 * w * h) return -1;
        return (ab - sa * sb / n) / Math.Sqrt((aa - sa * sa / n) * (bb - sb * sb / n) + 1e-9);
    }

    // Lay a sharp but crooked or off-center scan exactly over a well-framed one of the
    // same card. Returns the file made, or the guide itself when the two show different cards.
    public static string LineUp(string scan, string guide, string save, double least = 0.8)
    {
        using (var src = new Bitmap(scan)) using (var want = new Bitmap(guide))
        {
            double[] best = { 0, 1, 0, 0, 0, 1 }; double score = -1;
            double[] step = { 0.02, 0.01, 0.0025 }; int[] wide = { 55, 110, 220 };
            for (int level = 0; level < 3; level++)
            {
                int w = wide[level], h = (int)Math.Round(w * (double)want.Height / want.Width);
                float[] a = Grays(want, w, h), b = Grays(src, w, h);
                if (level == 0)   // try the likely places first, so the climb starts on the right hill
                    for (double s = 0.90; s <= 1.101; s += 0.02) for (double dx = -0.05; dx <= 0.051; dx += 0.01) for (double dy = -0.05; dy <= 0.051; dy += 0.01)
                    {
                        double[] m = { 0.5 - s / 2 + dx, s, 0, 0.5 - s / 2 + dy, 0, s };
                        double c = Alike(a, b, w, h, m);
                        if (c > score) { score = c; best = m; }
                    }
                else score = Alike(a, b, w, h, best);
                for (double by = step[level]; by > step[level] / 12; by /= 2)
                    for (bool better = true; better;)
                    {
                        better = false;
                        for (int k = 0; k < 12; k++)
                        {
                            // Change one number, keeping the middle of the card in place.
                            var m = (double[])best.Clone(); int j = k / 2; double d = k % 2 == 0 ? by : -by;
                            m[j] += d; if (j % 3 != 0) m[j < 3 ? 0 : 3] -= d / 2;
                            double c = Alike(a, b, w, h, m);
                            if (c > score + 1e-6) { score = c; best = m; better = true; }
                        }
                    }
            }
            if (score < least) return guide;
            const int High = 960; int wideOut = (int)Math.Round(High * (double)want.Width / want.Height);
            using (var done = new Bitmap(wideOut, High, PixelFormat.Format24bppRgb))
            using (var g = Graphics.FromImage(done))
            {
                g.Clear(Color.Black); g.InterpolationMode = InterpolationMode.HighQualityBicubic; g.PixelOffsetMode = PixelOffsetMode.HighQuality;
                // The map goes from guide to scan, and drawing needs the way back.
                double sw = src.Width, sh = src.Height;
                using (var back = new Matrix((float)(best[1] * sw / wideOut), (float)(best[4] * sh / wideOut), (float)(best[2] * sw / High), (float)(best[5] * sh / High), (float)(best[0] * sw), (float)(best[3] * sh)))
                {
                    back.Invert(); g.Transform = back;
                    g.DrawImage(src, new Rectangle(0, 0, src.Width, src.Height), 0, 0, src.Width, src.Height, GraphicsUnit.Pixel);
                }
                done.Save(save, ImageFormat.Png);
            }
            return save;
        }
    }

    // The same for a whole set; a file made earlier is used again.
    public static string[] LineUpAll(string[] scans, string[] guides, string[] saves)
    {
        var made = new string[scans.Length];
        Parallel.For(0, scans.Length, new ParallelOptions { MaxDegreeOfParallelism = Math.Max(1, Environment.ProcessorCount - 2) },
            i => made[i] = System.IO.File.Exists(saves[i]) ? saves[i] : LineUp(scans[i], guides[i], saves[i]));
        return made;
    }

    // Give a sharp scan the colors of a smaller, truer one of the same card: the color
    // change that brings the two pictures closest (least squares, held near "no change"
    // so that a picture with few colors cannot send it astray). Returns the file made.
    public static string Recolor(string scan, string truer, string save)
    {
        const int C = 48, R = 36, N = 4;
        Func<string, Color[]> sample = file =>
        {
            using (var b = new Bitmap(file))
            using (var small = Resize(b, new RectangleF((float)(Inner[0] * b.Width), (float)(Inner[1] * b.Height),
                (float)((Inner[2] - Inner[0]) * b.Width), (float)((Inner[3] - Inner[1]) * b.Height)), C, R))
                return Enumerable.Range(0, C * R).Select(i => small.GetPixel(i % C, i / C)).ToArray();
        };
        Color[] have = sample(scan), want = sample(truer);
        double hold = 0.01 * C * R;
        var left = new double[N, N]; var right = new double[N, 3];
        for (int i = 0; i < have.Length; i++)
        {
            double[] a = { have[i].R / 255.0, have[i].G / 255.0, have[i].B / 255.0, 1 }, b = { want[i].R / 255.0, want[i].G / 255.0, want[i].B / 255.0 };
            for (int r = 0; r < N; r++) { for (int c = 0; c < N; c++) left[r, c] += a[r] * a[c]; for (int c = 0; c < 3; c++) right[r, c] += a[r] * b[c]; }
        }
        for (int r = 0; r < N; r++) { left[r, r] += hold; if (r < 3) right[r, r] += hold; }
        for (int k = 0; k < N; k++)   // the left side is positive definite, so no pivoting
            for (int r = 0; r < N; r++)
            {
                if (r == k) continue;
                double f = left[r, k] / left[k, k];
                for (int c = 0; c < N; c++) left[r, c] -= f * left[k, c];
                for (int c = 0; c < 3; c++) right[r, c] -= f * right[k, c];
            }
        var colors = new ColorMatrix();
        for (int r = 0; r < N; r++) for (int c = 0; c < 3; c++) colors[r == 3 ? 4 : r, c] = (float)(right[r, c] / left[r, r]);
        using (var src = new Bitmap(scan))
        using (var done = Resize(src, new RectangleF(0, 0, src.Width, src.Height), src.Width, src.Height, colors))
            done.Save(save, ImageFormat.Png);
        return save;
    }

    // Mutants have a see-through white strip with their trait across the bottom of
    // the picture. MSE draws one too, over the lowest 20 of the picture's 321 rows,
    // but only half white, where the printed one is about two thirds white.
    const double StripPart = 20.0 / 321;
    // The strip and its words on a scan, as fractions of the scan.
    static readonly double[] StripRows = { 0.5812, 0.6064 }, WordRows = { 0.5865, 0.6025 }, WordCols = { 0.345, 0.74 };

    // Whiten an original picture where MSE's strip goes, to make up the difference.
    static void Whiten(Bitmap picture)
    {
        int tall = (int)Math.Round(picture.Height * StripPart);
        using (var g = Graphics.FromImage(picture)) using (var white = new SolidBrush(Color.FromArgb(92, Color.White)))
            g.FillRectangle(white, 0, picture.Height - tall, picture.Width, tall);
    }

    // Cut a mutant's picture from its scan. The printed words are wiped off the strip,
    // which is then darkened so that it looks like the print under MSE's own strip.
    // top is where the picture starts and middle its center, as fractions of the scan.
    public static double[] CropMutant(string scan, double top, double middle, double outAspect, string save)
    {
        using (var src = new Bitmap(scan))
        {
            int first = (int)(WordRows[0] * src.Height), last = (int)Math.Ceiling(WordRows[1] * src.Height);
            int from = (int)(WordCols[0] * src.Width), to = (int)(WordCols[1] * src.Width);
            // Average the neighbors, or traces of each letter would leave streaks.
            Func<int, Color[]> smooth = y => Enumerable.Range(from, to - from).Select(x =>
            {
                var near = Enumerable.Range(x - 10, 21).Select(i => src.GetPixel(i, y)).ToArray();
                return Color.FromArgb((int)near.Average(c => c.R), (int)near.Average(c => c.G), (int)near.Average(c => c.B));
            }).ToArray();
            Color[] above = smooth(first), below = smooth(last);
            for (int x = from; x < to; x++)
            {
                Color a = above[x - from], b = below[x - from];
                for (int y = first + 1; y < last; y++)
                {
                    double t = (double)(y - first) / (last - first);
                    src.SetPixel(x, y, Color.FromArgb((int)(a.R + (b.R - a.R) * t), (int)(a.G + (b.G - a.G) * t), (int)(a.B + (b.B - a.B) * t)));
                }
            }
            const int Wide = 800;
            int tall = (int)Math.Round(Wide / outAspect), strip = (int)Math.Round(tall * StripPart);
            double y0 = top * src.Height, y1 = StripRows[0] * src.Height - 2, h = y1 - y0;
            double w = h * Wide / (tall - strip), x0 = middle * src.Width - w / 2;
            var darker = new ColorMatrix();
            for (int c = 0; c < 3; c++) { darker[c, c] = 2; darker[4, c] = -1; }
            using (var art = Resize(src, new RectangleF((float)x0, (float)y0, (float)w, (float)h), Wide, tall - strip))
            using (var low = Resize(src, new RectangleF((float)x0, (float)(StripRows[0] * src.Height), (float)w, (float)((StripRows[1] - StripRows[0]) * src.Height)), Wide, strip, darker))
            using (var all = new Bitmap(Wide, tall, PixelFormat.Format24bppRgb)) using (var g = Graphics.FromImage(all))
            {
                g.DrawImage(art, new Rectangle(0, 0, Wide, tall - strip)); g.DrawImage(low, new Rectangle(0, tall - strip, Wide, strip));
                SaveJpeg(all, save);
            }
            return new[] { Math.Round(x0, 1), Math.Round(y0, 1), Math.Round(w, 1), Math.Round(StripRows[1] * src.Height - y0, 1) };
        }
    }

    static void SaveJpeg(Bitmap picture, string save)
    {
        using (var ps = new EncoderParameters(1))
        {
            ps.Param[0] = new EncoderParameter(System.Drawing.Imaging.Encoder.Quality, 95L);
            picture.Save(save, ImageCodecInfo.GetImageEncoders().First(e => e.MimeType == "image/jpeg"), ps);
        }
    }

    // Color change that gives the matched art the same balance as the scan.
    static ColorMatrix ColorsOf(ArtMatch m, string scan)
    {
        SizeF size; using (var s = new Bitmap(scan)) size = new SizeF(s.Width, s.Height);
        var want = ColorStats(scan, new RectangleF((float)(Inner[0] * size.Width), (float)(Inner[1] * size.Height),
            (float)((m.Right - Inner[0]) * size.Width), (float)((Inner[3] - Inner[1]) * size.Height)));
        var have = ColorStats(m.File, new RectangleF((float)m.X, (float)m.Y, (float)m.W, (float)m.H));
        var matrix = new ColorMatrix();
        for (int c = 0; c < 3; c++)
        {
            int channel = 2 - c;   // the matrix counts from red
            double gain = Math.Max(0.7, Math.Min(1.8, want[c + 3] / (have[c + 3] + 1e-6)));
            matrix[channel, channel] = (float)gain;
            matrix[4, channel] = (float)(want[c] - gain * have[c]);
        }
        return matrix;
    }

    // Cut the picture for the template's art box and save it. box is that area as
    // fractions of the scan. With colorsFrom, also match that scan's colors.
    // Returns the rectangle used, in art pixels.
    public static double[] Crop(ArtMatch m, double[] box, double outAspect, string save, string colorsFrom = null, bool mutant = false)
    {
        ColorMatrix colors = string.IsNullOrEmpty(colorsFrom) ? null : ColorsOf(m, colorsFrom);
        using (var src = new Bitmap(m.File))
        {
            double sx = m.W / (m.Right - Inner[0]), sy = m.H / (Inner[3] - Inner[1]);
            double x = m.X + (box[0] - Inner[0]) * sx, y = m.Y + (box[1] - Inner[1]) * sy;
            double w = (box[2] - box[0]) * sx, h = (box[3] - box[1]) * sy;
            // The box is a little bigger than the visible window, so it can poke
            // outside the art. Slide it back in, and shrink it only if it must.
            // The frame covers a strip at each side, so the art may end under it
            // (Resize fills the strip with the art's own edge, mirrored).
            const double Covered = 0.03;
            double fit = Math.Min(1, Math.Min(src.Width / (w * (1 - 2 * Covered)), src.Height / h));
            x += w * (1 - fit) / 2; y += h * (1 - fit) / 2; w *= fit; h *= fit;
            double strip = Covered * w;
            x = Math.Max(-strip, Math.Min(x, src.Width - w + strip)); y = Math.Max(0, Math.Min(y, src.Height - h));
            int ow = Math.Max(400, Math.Min(1200, (int)Math.Round(w))), oh = (int)Math.Round(ow / outAspect);
            using (var cut = Resize(src, new RectangleF((float)x, (float)y, (float)w, (float)h), ow, oh, colors))
            {
                if (mutant) Whiten(cut);
                SaveJpeg(cut, save);
            }
            return new[] { Math.Round(x, 1), Math.Round(y, 1), Math.Round(w, 1), Math.Round(h, 1) };
        }
    }
}
