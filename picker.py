"""Offline shopping list with explicit selection and quantity, no accounts or requests."""
from html import escape as esc
from datetime import datetime
from sources import CATEGORIES
from engine import CN

SCRIPT = """
const body = document.querySelector('tbody');
const selection = new Map();
const keyword = document.querySelector('#keyword');
const category = document.querySelector('#category');
function format(fen) {return '¥'+(fen/100).toFixed(2)}
function totals(items) {
    const sum=items.reduce((s,x)=>s+x.qty*x.price,0);
    const count=items.reduce((s,x)=>s+x.qty,0);
    return [sum,count];
}
function paint(){
    const items=[...selection.values()];
    const [sum,count]=totals(items);
    document.querySelector('#total').textContent=count+' 件 · '+format(sum);
    const cap=Number(document.querySelector('#budget').value)*100;
    document.querySelector('#left').textContent=cap>0 ? (sum>cap?'已超出 ':'剩余 ')+format(Math.abs(cap-sum)) : '';
    document.querySelector('#list').value=items.map(x=>x.qty+' × '+x.name+'  '+format(x.price*x.qty)+'  '+x.link).join('\\n');
}
function filter(){
    const q=keyword.value.trim().toLowerCase().split(/\\s+/);
    let count=0;
    for(const r of body.rows){
        const visible=(!category.value||category.value===r.dataset.cat)
          &&q.every(x=>r.textContent.toLowerCase().includes(x));
        r.hidden=!visible;
        if(visible)count++;
    }
    document.querySelector('#matches').textContent=count+' 条';
}
body.addEventListener('input',event=>{
    const r=event.target.closest('tr');
    const a=r.querySelector('a');
    const qty=Math.max(0,Math.min(999,Math.floor(Number(event.target.value)||0)));
    if(qty)selection.set(a.href,{qty,price:Number(r.dataset.price),name:a.textContent,link:a.href});
    else selection.delete(a.href);
    paint();
});
keyword.oninput=category.onchange=filter;
document.querySelector('#budget').oninput=paint;
document.querySelector('#sort').onclick=()=>{
    const values=[...body.rows].sort((a,b)=>Number(a.dataset.price)-Number(b.dataset.price));
    body.append(...values);
};
filter();
paint();
"""


def build(title,rows,candidate=False):
    options=''.join(f'<option value="{k}">{v}</option>' for k,v in CATEGORIES.items())
    controls="" if candidate else """<button id="sort">价格升序</button>"""
    note=("仅为公开推荐位，可能有误分类。请打开原页并用 inspect 核实 SKU，暂不计价。"
          if candidate else "填写数量即可计算预算。仅合计列表标价，不检查兼容性、库存或运费。刷新前可复制清单。")
    result=[]
    for item in rows:
        cat=item["category"]
        price=0 if candidate else item["price"]
        stamp=datetime.fromtimestamp(item["seen" if candidate else "observed"],CN)
        choice="" if candidate else f"""<td class="cost">¥{price/100:,.2f}</td>
                <td><input type="number" aria-label="数量" min="0" max="999" value="0"></td>"""
        tag="待核验" if candidate else f"{item['label']} · {item['sku']}"
        result.append(f"""<tr data-cat="{cat}" data-price="{price}"><td>{CATEGORIES[cat]}</td>
        <td><a href="{esc(item['url'])}" target="_blank" rel="noreferrer">{esc(item['title'])}</a>
        <small>{esc(tag)}</small></td>{choice}<td>{stamp:%m-%d %H:%M}</td></tr>""")
    columns="" if candidate else "<th>标价</th><th>数量</th>"
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>{esc(title)}</title><style>body{{margin:0;background:#10151c;color:#e6edf3;font:15px/1.65 system-ui}}
    main{{max-width:1140px;margin:auto;padding:0 16px}}h1{{margin:0;font-size:23px}}header{{background:#10151c;position:sticky;top:0;padding:10px 0;border-bottom:1px solid #38516b}}
    button,input,select,textarea{{padding:7px;border-radius:6px;border:1px solid #455665;color:inherit;background:#1b2634}}
    input[type=number]{{width:70px}}table{{width:100%;border-collapse:collapse}}td,th{{padding:10px;text-align:left;border-bottom:1px solid #293848}}
    a{{color:#b1d5ff;text-decoration:none}}small{{display:block;color:#a7b5cc}}.cost,b{{color:#65dbc1;white-space:nowrap}}
    textarea{{width:95%}}nav{{display:flex;gap:8px;flex-wrap:wrap;align-items:center}}section{{overflow:auto}}button{{cursor:pointer}}
    </style><main><header><h1>{esc(title)}</h1><small>{note}</small><nav>
    <input id="keyword" type="search" placeholder="空格分隔多个关键词"><select id="category"><option value="">全部</option>{options}</select>
    {controls}<span id="matches"></span></nav>
    <div {'hidden' if candidate else ''}>预算 ¥ <input type="number" min="0" id="budget"> <b id="total"></b> <span id="left"></span>
    <details><summary>展开已选清单</summary><textarea id="list" readonly rows="4"></textarea></details></div></header>
    <section><table><thead><tr><th>品类</th><th>商品</th>{columns}<th>北京时间</th></tr></thead>
    <tbody>{''.join(result)}</tbody></table></section></main><script>{SCRIPT}</script></html>"""
