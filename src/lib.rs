use pyo3::prelude::*;
use rstar::primitives::{GeomWithData, Rectangle};
use rstar::{RTree, AABB};

type SpatialNode = GeomWithData<Rectangle<[f64; 2]>, usize>;

#[pyclass]
#[derive(Clone, Debug)]
pub struct TextSpan {
    #[pyo3(get, set)]
    pub page: usize,
    #[pyo3(get, set)]
    pub x0: f64,
    #[pyo3(get, set)]
    pub y0: f64,
    #[pyo3(get, set)]
    pub x1: f64,
    #[pyo3(get, set)]
    pub y1: f64,
    #[pyo3(get, set)]
    pub text: String,
}

#[pymethods]
impl TextSpan {
    #[new]
    pub fn new(page: usize, x0: f64, y0: f64, x1: f64, y1: f64, text: String) -> Self {
        Self { page, x0, y0, x1, y1, text }
    }
}

#[pyclass]
pub struct SpatialTableIndex {
    spans: Vec<TextSpan>,
    tree: RTree<SpatialNode>,
    page_stride: f64,
}

#[pymethods]
impl SpatialTableIndex {
    #[new]
    #[pyo3(signature = (spans, page_stride=1000.0))]
    pub fn new(spans: Vec<TextSpan>, page_stride: f64) -> Self {
        let nodes: Vec<SpatialNode> = spans
            .iter()
            .enumerate()
            .filter(|(_, s)| {
                !s.text.trim().is_empty()
                    && s.x0.is_finite()
                    && s.y0.is_finite()
                    && s.x1.is_finite()
                    && s.y1.is_finite()
            })
            .map(|(idx, s)| {
                let offset_y = (s.page as f64) * page_stride;
                let rect = Rectangle::from_corners(
                    [s.x0.min(s.x1), s.y0.min(s.y1) + offset_y],
                    [s.x0.max(s.x1), s.y0.max(s.y1) + offset_y],
                );
                GeomWithData::new(rect, idx)
            })
            .collect();

        let tree = RTree::bulk_load(nodes);
        Self { spans, tree, page_stride }
    }

    /// Query all text spans intersecting a normalized bounding region across pages
    pub fn query_region(&self, min_x: f64, min_y: f64, max_x: f64, max_y: f64) -> Vec<TextSpan> {
        let envelope = AABB::from_corners(
            [min_x.min(max_x), min_y.min(max_y)],
            [min_x.max(max_x), min_y.max(max_y)],
        );
        self.tree
            .locate_in_envelope_intersecting(&envelope)
            .map(|node| self.spans[node.data].clone())
            .collect()
    }

    /// Stitch broken table rows across page boundaries via X-column projection & Y-band clustering
    #[pyo3(signature = (y_tol=4.5, x_col_tol=18.0))]
    pub fn reconstruct_grid(&self, y_tol: f64, x_col_tol: f64) -> Vec<Vec<String>> {
        if self.spans.is_empty() {
            return Vec::new();
        }

        // 1. Project non-empty, finite spans onto continuous virtual Y-axis
        let mut items: Vec<(f64, f64, &str)> = self
            .spans
            .iter()
            .filter(|s| {
                !s.text.trim().is_empty()
                    && s.x0.is_finite()
                    && s.y0.is_finite()
                    && s.x1.is_finite()
                    && s.y1.is_finite()
            })
            .map(|s| {
                let vy = (s.page as f64) * self.page_stride + (s.y0 + s.y1) * 0.5;
                let vx = (s.x0 + s.x1) * 0.5;
                (vy, vx, s.text.trim())
            })
            .collect();

        if items.is_empty() {
            return Vec::new();
        }

        items.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));

        // 2. Discover canonical column anchors via exact-centroid 1D clustering on X centers
        let mut xs: Vec<f64> = items.iter().map(|i| i.1).collect();
        xs.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));

        let mut anchor_stats: Vec<(f64, usize)> = Vec::new();
        for x in xs {
            if let Some((sum, count)) = anchor_stats.last_mut() {
                let centroid = *sum / (*count as f64);
                if (x - centroid).abs() <= x_col_tol {
                    *sum += x;
                    *count += 1;
                    continue;
                }
            }
            anchor_stats.push((x, 1));
        }
        let col_anchors: Vec<f64> = anchor_stats
            .into_iter()
            .map(|(sum, count)| sum / (count as f64))
            .collect();

        // 3. Group into horizontal row bands around running band Y-centroid
        let mut rows: Vec<Vec<(f64, &str)>> = Vec::new();
        let mut row_y_sum = items[0].0;
        let mut current_row: Vec<(f64, &str)> = Vec::new();

        for (vy, vx, text) in items {
            if current_row.is_empty() {
                row_y_sum = vy;
                current_row.push((vx, text));
                continue;
            }
            let current_y = row_y_sum / (current_row.len() as f64);
            if (vy - current_y).abs() <= y_tol {
                row_y_sum += vy;
                current_row.push((vx, text));
            } else {
                rows.push(current_row);
                current_row = vec![(vx, text)];
                row_y_sum = vy;
            }
        }
        if !current_row.is_empty() {
            rows.push(current_row);
        }

        // 4. Align cells to nearest column anchor (preserve left-to-right token order within each band)
        let num_cols = col_anchors.len();
        rows.into_iter()
            .map(|mut row| {
                row.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal));
                let mut grid_row = vec![String::new(); num_cols];
                for (vx, text) in row {
                    let mut best_col = 0;
                    let mut best_dist = f64::MAX;
                    for (c_idx, &anchor) in col_anchors.iter().enumerate() {
                        let d = (vx - anchor).abs();
                        if d < best_dist {
                            best_dist = d;
                            best_col = c_idx;
                        }
                    }
                    if grid_row[best_col].is_empty() {
                        grid_row[best_col] = text.to_string();
                    } else {
                        grid_row[best_col].push(' ');
                        grid_row[best_col].push_str(text);
                    }
                }
                grid_row
            })
            .collect()
    }
}

#[pymodule]
fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<TextSpan>()?;
    m.add_class::<SpatialTableIndex>()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_row_band_preserves_left_to_right_order_with_y_jitter() {
        let spans = vec![
            TextSpan::new(0, 74.0, 100.0, 104.0, 112.0, "Assets".to_string()),
            TextSpan::new(0, 40.0, 101.5, 70.0, 113.5, "Total".to_string()),
            TextSpan::new(0, 220.0, 100.5, 280.0, 112.5, "500.00".to_string()),
        ];
        let idx = SpatialTableIndex::new(spans, 842.0);
        let grid = idx.reconstruct_grid(4.5, 40.0);
        assert_eq!(grid, vec![vec!["Total Assets".to_string(), "500.00".to_string()]]);
    }

    #[test]
    fn test_column_centroid_and_normalized_query_region() {
        let spans = vec![
            TextSpan::new(0, 90.0, 10.0, 110.0, 20.0, "10.00".to_string()),
            TextSpan::new(0, 90.0, 30.0, 110.0, 40.0, "20.00".to_string()),
            TextSpan::new(0, 90.0, 50.0, 110.0, 60.0, "30.00".to_string()),
            TextSpan::new(0, 108.0, 70.0, 124.0, 80.0, "40.00".to_string()),
        ];
        let idx = SpatialTableIndex::new(spans, 842.0);
        // Inverted corners should still return the intersecting spans
        assert_eq!(idx.query_region(120.0, 45.0, 85.0, 5.0).len(), 2);
        let grid = idx.reconstruct_grid(4.5, 18.0);
        assert_eq!(grid.len(), 4);
        assert_eq!(grid[3], vec!["40.00".to_string()]);
    }

    #[test]
    fn test_row_band_centroid_and_empty_span_filtering() {
        let spans = vec![
            TextSpan::new(0, 40.0, 100.0, 80.0, 110.0, "  ".to_string()),
            TextSpan::new(0, 40.0, 100.0, 90.0, 112.0, "Cash".to_string()),
            TextSpan::new(0, 150.0, 103.5, 200.0, 115.5, "10.00".to_string()),
            TextSpan::new(0, 260.0, 104.0, 310.0, 116.0, "20.00".to_string()),
            TextSpan::new(0, 370.0, 106.0, 420.0, 118.0, "30.00".to_string()),
        ];
        let idx = SpatialTableIndex::new(spans, 842.0);
        let grid = idx.reconstruct_grid(4.0, 20.0);
        assert_eq!(
            grid,
            vec![vec![
                "Cash".to_string(),
                "10.00".to_string(),
                "20.00".to_string(),
                "30.00".to_string(),
            ]]
        );
    }
}
