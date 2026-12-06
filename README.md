# Chrome 插件市场雷达
独立项目重构，仅官方公开商品页和公开专题/分类发现。旧评论采集、第三方数据接口及相关工作流不再保留于当前主分支。Git 历史未重写，其他项目不动。
- 每日 UTC 01:17（北京时间 09:17）定时采集，最多40款/次，保存 data/YYYY-MM-DD.json；同日合并。
- python -m unittest -v; pip install playwright==1.51.0; python -m playwright install chromium; python main.py; python report.py
- docs/index.html 为静态中文看板，下载 Actions artifact 后打开。未启用公开站点。
- 7/30/90 天窗口要求确切同日基线，仅比较同时存在的插件。用户数为官方展示的取整量；评分人数为辅助信号。固定样本总量趋势避免覆盖变化造成假增长。
- 上架时间仅在官方明确字段存在时保留；首次发现和更新时间不是上架时间。首次建库不计为新上架。真实上架趋势、集中上架分类与首次发现趋势分别统计。
- 当前是有限样本，不能当作 Chrome 全市场；尚未验证 sitemap 扩展、完整分类字段和真实日期覆盖；不制造历史。仓库目前 public，仅存公开商品元数据，不存评论或用户身份。
