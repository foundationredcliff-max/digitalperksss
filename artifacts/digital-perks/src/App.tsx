import { type ReactNode, useEffect, useMemo, useState } from 'react';
import { QueryClient, QueryClientProvider, useQueryClient } from '@tanstack/react-query';
import * as API from '@workspace/api-client-react';
import { setBaseUrl } from '@workspace/api-client-react';
import type { CampaignInput, CategoryInput, CouponInput, CustomEmojiInput, ProductInput, ShopSettingsInput } from '@workspace/api-client-react';
import { ErrorBoundary } from '@/components/error-boundary';
import { Toaster } from '@/components/ui/toaster';
import { TooltipProvider } from '@/components/ui/tooltip';
import NotFound from '@/pages/not-found';
import { Route, Switch, useLocation, useRoute, Link, Router as WouterRouter } from 'wouter';
import { Activity, ArrowLeft, ArrowUpRight, BadgePercent, Boxes, ChevronRight, CircleDollarSign, CreditCard, Headset, LayoutDashboard, Menu, Package, Plus, RefreshCw, Search, Send, Settings2, ShieldCheck, Smile, Tag, Users, X, type LucideIcon } from 'lucide-react';

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: 1, staleTime: 20_000, refetchOnWindowFocus: true } } });
setBaseUrl('/digital-perks-api');
const navItems: { path: string; label: string; icon: LucideIcon; group: string }[] = [
  { path: '/', label: 'Overview', icon: LayoutDashboard, group: 'WORKSPACE' },
  { path: '/products', label: 'Products', icon: Package, group: 'WORKSPACE' },
  { path: '/categories', label: 'Categories', icon: Boxes, group: 'WORKSPACE' },
  { path: '/orders', label: 'Orders', icon: CreditCard, group: 'WORKSPACE' },
  { path: '/customers', label: 'Customers', icon: Users, group: 'RELATIONSHIPS' },
  { path: '/coupons', label: 'Coupons', icon: BadgePercent, group: 'RELATIONSHIPS' },
  { path: '/support', label: 'Support', icon: Headset, group: 'RELATIONSHIPS' },
  { path: '/emoji-library', label: 'Emoji library', icon: Smile, group: 'TOOLS' },
  { path: '/campaigns', label: 'Campaigns', icon: Send, group: 'TOOLS' },
  { path: '/payments', label: 'Payments', icon: CircleDollarSign, group: 'TOOLS' },
  { path: '/settings', label: 'Settings', icon: Settings2, group: 'SHOP' },
];
type Field = { name: string; label: string; value?: string | number | boolean | null; type?: string; options?: string[]; required?: boolean; hint?: string };
type FormModalProps = { title: string; fields: Field[]; onClose: () => void; onSubmit: (data: Record<string, string | boolean>) => void; busy?: boolean; submitLabel?: string };

function FormModal({ title, fields, onClose, onSubmit, busy, submitLabel = 'Save changes' }: FormModalProps) {
  const [values, setValues] = useState<Record<string, string | boolean>>(() => Object.fromEntries(fields.map(f => [f.name, f.type === 'checkbox' ? Boolean(f.value) : String(f.value ?? '')])));
  return <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/65 p-4" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
    <form className="surface w-full max-w-lg p-6 shadow-2xl" onSubmit={e => { e.preventDefault(); onSubmit(values); }}>
      <div className="mb-5 flex items-start justify-between"><div><div className="mb-1 text-[10px] font-extrabold tracking-[.18em] text-primary">DIGITAL PERKS BOT</div><h2 className="text-xl font-extrabold">{title}</h2></div><button type="button" data-testid="button-close-dialog" className="btn btn-quiet !p-2" onClick={onClose}><X size={17}/></button></div>
      <div className="grid gap-4">{fields.map(f => <label key={f.name} className={f.type === 'checkbox' ? 'flex items-center justify-between rounded-lg border border-border bg-background/60 px-3 py-3' : 'grid gap-1.5'}>
        <span className="text-xs font-bold text-muted-foreground">{f.label}</span>
        {f.type === 'checkbox' ? <input data-testid={`input-${f.name}`} type="checkbox" checked={Boolean(values[f.name])} onChange={e => setValues(v => ({ ...v, [f.name]: e.target.checked }))} className="h-4 w-4 accent-[hsl(var(--primary))]" /> :
          f.options ? <select data-testid={`input-${f.name}`} className="field" value={String(values[f.name] ?? '')} onChange={e => setValues(v => ({ ...v, [f.name]: e.target.value }))}>{f.options.map(x => <option key={x} value={x}>{x}</option>)}</select> :
          f.type === 'textarea' ? <textarea data-testid={`input-${f.name}`} className="field min-h-24 resize-y" required={f.required} value={String(values[f.name] ?? '')} onChange={e => setValues(v => ({ ...v, [f.name]: e.target.value }))} /> :
          <input data-testid={`input-${f.name}`} className="field" type={f.type ?? 'text'} required={f.required} value={String(values[f.name] ?? '')} onChange={e => setValues(v => ({ ...v, [f.name]: e.target.value }))} />}
        {f.hint && <span className="text-[11px] text-muted-foreground">{f.hint}</span>}
      </label>)}</div>
      <div className="mt-6 flex justify-end gap-2"><button className="btn" type="button" onClick={onClose}>Cancel</button><button data-testid="button-submit-dialog" className="btn btn-primary min-w-32" disabled={busy}>{busy ? 'Saving…' : submitLabel}</button></div>
    </form>
  </div>;
}

function Shell({ children }: { children: ReactNode }) {
  const [location, setLocation] = useLocation();
  const [open, setOpen] = useState(false);
  const qc = useQueryClient();
  const logout = API.useLogoutAdmin();
  const current = navItems.find(i => i.path === location);
  return <div className="min-h-[100dvh] bg-background">
    <aside className={`fixed inset-y-0 left-0 z-40 flex w-[248px] flex-col border-r border-sidebar-border bg-sidebar px-4 py-5 transition-transform md:translate-x-0 ${open ? 'translate-x-0' : '-translate-x-full'}`}>
      <div className="mb-9 flex items-center gap-3 px-2">
        <div className="grid h-10 w-10 place-items-center rounded-xl bg-primary text-background"><Tag size={19}/></div>
        <div><div className="text-[14px] font-extrabold tracking-tight text-foreground">digital perks</div><div className="mt-0.5 text-[9px] font-bold tracking-[.16em] text-muted-foreground">SHOP CONTROL</div></div>
      </div>
      <nav className="flex-1 space-y-6 overflow-auto">{['WORKSPACE','RELATIONSHIPS','TOOLS','SHOP'].map(group => <div key={group}><div className="mb-2 px-3 text-[9px] font-extrabold tracking-[.18em] text-muted-foreground/70">{group}</div><div className="space-y-1">{navItems.filter(x => x.group === group).map(item => { const Icon = item.icon; return <Link key={item.path} href={item.path} onClick={() => setOpen(false)} data-testid={`link-nav-${item.label.toLowerCase().replaceAll(' ','-')}`} className={`flex items-center gap-3 rounded-lg px-3 py-2.5 text-xs font-bold transition-colors ${location === item.path ? 'bg-accent text-accent-foreground' : 'text-sidebar-foreground hover:bg-secondary hover:text-foreground'}`}><Icon size={16}/><span>{item.label}</span>{item.path === '/orders' && <span className="ml-auto h-1.5 w-1.5 rounded-full bg-primary"/>}</Link>; })}</div></div>)}</nav>
      <div className="mt-6 rounded-xl border border-sidebar-border bg-card/70 p-3.5"><div className="flex items-center gap-2 text-xs font-bold"><span className="h-2 w-2 rounded-full bg-primary"/><span>Operator workspace</span></div><p className="mb-0 mt-2 text-[10px] leading-relaxed text-muted-foreground">Catalog, payments and customer care in one place.</p></div>
    </aside>
    {open && <button aria-label="Close menu" className="fixed inset-0 z-30 bg-black/60 md:hidden" onClick={() => setOpen(false)}/>}
    <main className="min-h-[100dvh] md:pl-[248px]">
      <header className="sticky top-0 z-20 flex h-[66px] items-center justify-between border-b border-border bg-background/90 px-4 backdrop-blur md:px-9">
        <div className="flex items-center gap-3"><button className="btn btn-quiet !p-2 md:hidden" aria-label="Open menu" onClick={() => setOpen(true)}><Menu size={18}/></button><span className="text-xs text-muted-foreground">Control room</span><ChevronRight size={13} className="text-muted-foreground/60"/><span className="text-xs font-bold">{current?.label ?? 'Overview'}</span></div>
        <div className="flex items-center gap-3"><span className="hidden items-center gap-2 text-[10px] font-bold text-muted-foreground sm:flex"><ShieldCheck size={13} className="text-primary"/>ADMIN SESSION</span><span className="grid h-8 w-8 place-items-center rounded-full border border-border bg-secondary text-[10px] font-extrabold">DP</span><button data-testid="button-admin-logout" className="btn !px-2.5 !py-1.5 text-[10px]" disabled={logout.isPending} onClick={() => logout.mutate(undefined, { onSuccess: () => { qc.clear(); setLocation('/login'); } })}>{logout.isPending ? 'Signing out…' : 'Sign out'}</button></div>
      </header>
      <div className="mx-auto max-w-[1440px] p-4 pb-12 md:p-9">{children}</div>
    </main>
  </div>;
}

function PageTitle({ eyebrow, title, detail, action }: { eyebrow: string; title: string; detail: string; action?: ReactNode }) {
  return <div className="mb-7 flex flex-wrap items-end justify-between gap-4"><div><div className="mb-2 text-[9px] font-extrabold tracking-[.2em] text-primary">{eyebrow}</div><h1 className="text-[25px] font-extrabold tracking-[-.04em] md:text-[30px]">{title}</h1><p className="mb-0 mt-1 text-xs text-muted-foreground">{detail}</p></div>{action}</div>;
}
function QueryState({ loading, error, retry, empty, children }: { loading: boolean; error: unknown; retry: () => void; empty: boolean; children: ReactNode }) {
  if (loading) return <div className="space-y-3">{[0,1,2].map(i => <div key={i} className="h-16 animate-pulse rounded-xl border border-border bg-card/70"/>)}</div>;
  if (error) return <div className="surface grid place-items-center px-5 py-14 text-center"><div className="mb-3 grid h-10 w-10 place-items-center rounded-full bg-destructive/10 text-destructive"><RefreshCw size={17}/></div><h3 className="font-bold">We couldn't load this view</h3><p className="mb-4 mt-1 max-w-sm text-xs text-muted-foreground">The shop service did not return data. Your existing records have not been changed.</p><button className="btn" onClick={retry}>Try again</button></div>;
  if (empty) return <div className="surface grid place-items-center px-5 py-14 text-center"><div className="mb-3 grid h-10 w-10 place-items-center rounded-full bg-accent text-primary"><Activity size={18}/></div><h3 className="font-bold">Nothing here yet</h3><p className="mb-0 mt-1 max-w-sm text-xs text-muted-foreground">Records will appear here once they exist in your shop.</p></div>;
  return <>{children}</>;
}
function DataTable({ columns, rows, search }: { columns: { label: string; render: (row: any) => ReactNode }[]; rows: any[]; search?: (row: any) => string }) {
  const [filter, setFilter] = useState('');
  const filtered = useMemo(() => rows.filter(r => !filter || (search?.(r) ?? JSON.stringify(r)).toLowerCase().includes(filter.toLowerCase())), [rows, filter, search]);
  return <div className="surface overflow-hidden">
    <div className="flex items-center justify-between border-b border-border px-4 py-3"><div className="text-xs font-bold">{filtered.length} {filtered.length === 1 ? 'record' : 'records'}</div><label className="relative block w-full max-w-[220px]"><Search size={14} className="absolute left-3 top-2.5 text-muted-foreground"/><input aria-label="Search records" data-testid="input-search-records" className="field !py-2 !pl-9 text-[11px]" placeholder="Search records" value={filter} onChange={e => setFilter(e.target.value)}/></label></div>
    <div className="overflow-x-auto"><table className="w-full min-w-[680px] text-left"><thead><tr className="border-b border-border bg-background/40">{columns.map(c => <th key={c.label} className="px-4 py-3 text-[9px] font-extrabold tracking-[.12em] text-muted-foreground">{c.label}</th>)}</tr></thead><tbody>{filtered.map((row, i) => <tr key={row.id ?? row.telegram_id ?? row.order_code ?? i} data-testid={`row-record-${row.id ?? row.telegram_id ?? i}`} className="border-b border-border/70 last:border-0 hover:bg-secondary/30">{columns.map(c => <td key={c.label} className="px-4 py-3.5 text-xs">{c.render(row)}</td>)}</tr>)}</tbody></table></div>
    {filtered.length === 0 && <div className="px-5 py-8 text-center text-xs text-muted-foreground">No matching records.</div>}
  </div>;
}
const money = (v?: string | number | null) => v == null ? '—' : `${Number(v).toLocaleString(undefined, { maximumFractionDigits: 2 })} USDT`;
const date = (v?: string | null) => v ? new Date(v).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' }) : '—';
function TransactionRef({ hash, provider }: { hash?: string | null; provider?: string | null }) { return hash ? <a className="mono text-[10px] text-primary hover:underline" href={`https://bscscan.com/tx/${encodeURIComponent(hash)}`} target="_blank" rel="noreferrer" title={hash}>{hash.slice(0,13)}…</a> : provider ? <span className="mono text-[10px]" title={provider}>{provider}</span> : <>—</>; }
function Status({ value }: { value: string }) { const s = value.toLowerCase(); return <span className={`badge ${['paid','completed','active','success','confirmed','open','sent','complimentary'].includes(s) ? 'good' : ['pending','processing','new','confirming','manual','sending','partial'].includes(s) ? 'warn' : ['failed','cancelled','closed','inactive','rejected','expired'].includes(s) ? 'bad' : ''}`}>{value}</span>; }
function Stat({ label, value, sub, icon: Icon, trend }: { label: string; value: string; sub: string; icon: LucideIcon; trend?: string }) { return <div className="surface p-4 md:p-5"><div className="flex items-center justify-between"><div className="text-[10px] font-extrabold tracking-[.1em] text-muted-foreground">{label}</div><div className="grid h-8 w-8 place-items-center rounded-lg bg-accent text-primary"><Icon size={15}/></div></div><div className="mt-4 flex items-baseline gap-2"><div className="mono text-[22px] font-medium tracking-tight">{value}</div>{trend && <span className="flex items-center gap-0.5 text-[10px] text-primary"><ArrowUpRight size={12}/>{trend}</span>}</div><div className="mt-1 text-[10px] text-muted-foreground">{sub}</div></div>; }

function Overview() {
  const q = API.useGetDashboard();
  const d = q.data;
  return <><PageTitle eyebrow="LIVE SHOP PULSE" title="Good to have you back." detail="A clear view of what’s happening across your shop right now." action={<button className="btn" onClick={() => q.refetch()}><RefreshCw size={14}/>Refresh data</button>}/>
    <QueryState loading={q.isLoading} error={q.error} retry={() => q.refetch()} empty={!d && !q.isLoading && !q.error}>
      {d && <><div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">{[
        {label:'Gross revenue',value:money(d.revenue_usdt),sub:'Total processed through shop',icon:CircleDollarSign},
        {label:'Orders placed',value:d.orders_total.toLocaleString(),sub:`${d.orders_pending} awaiting payment`,icon:CreditCard},
        {label:'Customers',value:d.customers_total.toLocaleString(),sub:`${d.referrals_total} referrals tracked`,icon:Users},
        {label:'Live catalog',value:d.products_total.toLocaleString(),sub:'Products in your storefront',icon:Package},
      ].map(x => <Stat key={x.label} {...x}/>)}</div>
      <div className="mt-5 grid gap-5 xl:grid-cols-[1.55fr_1fr]">
        <section className="surface overflow-hidden"><div className="flex items-center justify-between border-b border-border px-5 py-4"><div><h2 className="m-0 text-sm font-extrabold">Recent orders</h2><p className="mb-0 mt-1 text-[10px] text-muted-foreground">The latest activity from your storefront</p></div><Link className="text-[10px] font-bold text-primary hover:underline" href="/orders">All orders <ChevronRight className="inline" size={12}/></Link></div>
          {d.recent_orders.length ? <DataTable columns={[
            {label:'ORDER',render:r=><span className="mono font-medium">{r.order_code}</span>},
            {label:'CUSTOMER',render:r=><span>{r.customer_name}<small className="mt-1 block text-[10px] text-muted-foreground">ID {r.telegram_id}</small></span>},
            {label:'AMOUNT',render:r=><span className="mono">{money(r.amount_usdt)}</span>},
            {label:'STATUS',render:r=><Status value={r.status}/>},
          ]} rows={d.recent_orders} search={r=>`${r.order_code} ${r.customer_name} ${r.status}`}/> : <div className="p-8 text-center text-xs text-muted-foreground">No orders have been placed yet.</div>}
        </section>
        <section className="surface p-5"><div className="mb-5"><h2 className="m-0 text-sm font-extrabold">Top products</h2><p className="mb-0 mt-1 text-[10px] text-muted-foreground">By recorded sales volume</p></div>
          {d.top_products.length ? <div className="space-y-5">{d.top_products.map((p,i) => { const max = Math.max(...d.top_products.map(x=>x.units_sold),1); return <div key={p.product_name}><div className="mb-2 flex items-center gap-3"><span className="mono text-[10px] text-muted-foreground">0{i+1}</span><span className="flex-1 truncate text-xs font-bold">{p.product_name}</span><span className="mono text-[10px] text-muted-foreground">{p.units_sold} sold</span><span className="mono w-20 text-right text-[10px]">{money(p.revenue_usdt)}</span></div><div className="h-1.5 overflow-hidden rounded-full bg-secondary"><div className="h-full rounded-full bg-primary" style={{width:`${Math.max(6,p.units_sold/max*100)}%`}}/></div></div>; })}</div> : <div className="rounded-lg border border-dashed border-border p-8 text-center text-xs text-muted-foreground">Sales data will appear here as orders are fulfilled.</div>}
        </section>
      </div>
      <div className="mt-5 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-border bg-card/60 px-5 py-4"><div className="flex items-center gap-3"><div className="grid h-9 w-9 place-items-center rounded-lg bg-accent text-primary"><ShieldCheck size={17}/></div><div><div className="text-xs font-bold">Your control room is in sync</div><div className="mt-1 text-[10px] text-muted-foreground">Current shop totals are read directly from the admin API.</div></div></div><span className="mono text-[10px] text-muted-foreground">USDT · TELEGRAM</span></div></>}
    </QueryState>
  </>;
}

function ProductsPage() {
  const q=API.useListProducts(); const cats=API.useListCategories(); const qc=useQueryClient();
  const create=API.useCreateProduct(); const update=API.useUpdateProduct(); const del=API.useDeleteProduct();
  const [form,setForm]=useState<ProductInput|null>(null); const [edit,setEdit]=useState<any>(null);
  const refresh=()=>{qc.invalidateQueries({queryKey:API.getListProductsQueryKey()});qc.invalidateQueries({queryKey:API.getGetDashboardQueryKey()});};
  const fields:Field[]=[
    {name:'name',label:'Product name',value:edit?.name,required:true},{name:'description',label:'Short description',type:'textarea',value:edit?.description??''},
    {name:'category_id',label:'Category',options:['Uncategorized',...(cats.data??[]).map(c=>c.name)],value:edit?.category_name??'Uncategorized',hint:'Choose where buyers find this item.'},
    {name:'price_usdt',label:'Price in USDT',type:'number',value:edit?.price_usdt??'',required:true},
    {name:'stock',label:'Available stock',type:'number',value:edit?.stock??0,required:true},
    {name:'delivery_type',label:'Delivery type',options:['text','file','manual'],value:edit?.delivery_type??'text'},
    {name:'delivery_content',label:'Delivery content',type:'textarea',value:edit?.delivery_content??'',hint:'Text content or Telegram file_id. Use {{emoji:label}} for saved custom emojis.'},
    {name:'image_url',label:'Image URL (optional)',value:edit?.image_url??''},{name:'custom_emoji_id',label:'Custom emoji ID (optional)',value:edit?.custom_emoji_id??''},
    {name:'is_active',label:'Visible in storefront',type:'checkbox',value:edit?.is_active??true},{name:'is_hot',label:'Feature as popular',type:'checkbox',value:edit?.is_hot??false},
  ];
  return <><PageTitle eyebrow="CATALOG / PRODUCTS" title="Products" detail="Manage the digital goods available in your Telegram shop." action={<button className="btn btn-primary" onClick={()=>{setEdit(null);setForm({} as ProductInput)}}><Plus size={15}/>Add product</button>}/>
    <QueryState loading={q.isLoading} error={q.error} retry={()=>q.refetch()} empty={!q.data?.length&&!q.isLoading&&!q.error}>
    {q.data?.length ? <DataTable rows={q.data} search={r=>`${r.name} ${r.category_name??''}`} columns={[
      {label:'PRODUCT',render:r=><div className="flex items-center gap-3">{r.image_url?<img className="h-9 w-9 rounded-lg object-cover" src={r.image_url} alt=""/>:<div className="grid h-9 w-9 place-items-center rounded-lg bg-secondary text-muted-foreground"><Package size={15}/></div>}<span className="font-bold">{r.name}<small className="mt-1 block text-[10px] text-muted-foreground">{r.category_name||'Uncategorized'} · {r.delivery_type}</small></span></div>},
      {label:'PRICE',render:r=><span className="mono">{money(r.price_usdt)}</span>},{label:'STOCK',render:r=><span className="mono">{r.stock}</span>},{label:'STATUS',render:r=><Status value={r.is_active?'Active':'Inactive'}/>},
      {label:'ACTIONS',render:r=><div className="flex gap-1"><button className="btn !px-2.5 !py-1.5 text-[10px]" onClick={()=>{setEdit(r);setForm({} as ProductInput)}}>Edit</button><button className="btn btn-danger !px-2.5 !py-1.5 text-[10px]" onClick={()=>{if(confirm(`Archive ${r.name}?`)) del.mutate({productId:r.id},{onSuccess:refresh})}}>Archive</button></div>}
    ]}/> : null}</QueryState>
    {form && <FormModal title={edit?'Edit product':'Create product'} fields={fields} busy={create.isPending||update.isPending} onClose={()=>setForm(null)} onSubmit={v=>{
      const selectedCategory=(cats.data??[]).find(c=>c.name===String(v.category_id));
      const data:ProductInput={category_id:selectedCategory?.id??null,name:String(v.name).trim(),description:String(v.description),price_usdt:String(v.price_usdt),stock:Number(v.stock),delivery_type:String(v.delivery_type) as ProductInput['delivery_type'],delivery_content:String(v.delivery_content),image_url:String(v.image_url)||null,custom_emoji_id:String(v.custom_emoji_id)||null,is_active:Boolean(v.is_active),is_hot:Boolean(v.is_hot)};
      const done=()=>{setForm(null);refresh();}; if(edit) update.mutate({productId:edit.id,data},{onSuccess:done}); else create.mutate({data},{onSuccess:done});
    }}/>}
  </>;
}

function CategoriesPage() {
  const q=API.useListCategories();const qc=useQueryClient();const create=API.useCreateCategory();const update=API.useUpdateCategory();const del=API.useDeleteCategory();const [modal,setModal]=useState<any>(false);
  const refresh=()=>{qc.invalidateQueries({queryKey:API.getListCategoriesQueryKey()});qc.invalidateQueries({queryKey:API.getListProductsQueryKey()});};
  return <><PageTitle eyebrow="CATALOG / ORGANIZATION" title="Categories" detail="Keep the storefront easy to browse and neatly grouped." action={<button className="btn btn-primary" onClick={()=>setModal({})}><Plus size={15}/>New category</button>}/>
  <QueryState loading={q.isLoading} error={q.error} retry={()=>q.refetch()} empty={!q.data?.length&&!q.isLoading&&!q.error}>{q.data?.length?<DataTable rows={q.data} search={r=>r.name} columns={[
    {label:'CATEGORY',render:r=><span className="font-bold">{r.name}</span>},{label:'SORT ORDER',render:r=><span className="mono">{r.sort_order}</span>},{label:'VISIBILITY',render:r=><Status value={r.is_active?'Active':'Inactive'}/>},
    {label:'ACTIONS',render:r=><div className="flex gap-1"><button className="btn !px-2.5 !py-1.5 text-[10px]" onClick={()=>setModal(r)}>Edit</button><button className="btn btn-danger !px-2.5 !py-1.5 text-[10px]" onClick={()=>{if(confirm(`Archive category “${r.name}”?`))del.mutate({categoryId:r.id},{onSuccess:refresh})}}>Archive</button></div>}
  ]}/>:null}</QueryState>
  {modal!==false&&<FormModal title={modal.id?'Edit category':'Create category'} fields={[{name:'name',label:'Name',value:modal.name,required:true},{name:'sort_order',label:'Sort position',type:'number',value:modal.sort_order??0},{name:'is_active',label:'Available in shop',type:'checkbox',value:modal.is_active??true}]} busy={create.isPending||update.isPending} onClose={()=>setModal(false)} onSubmit={v=>{const data:CategoryInput={name:String(v.name).trim(),sort_order:Number(v.sort_order),is_active:Boolean(v.is_active)};const done=()=>{setModal(false);refresh()};if(modal.id)update.mutate({categoryId:modal.id,data},{onSuccess:done});else create.mutate({data},{onSuccess:done})}}/>}
  </>;
}

function OrdersPage() {
 const q=API.useListOrders();const qc=useQueryClient();const markDelivered=API.useMarkManualOrderDelivered();
 return <><PageTitle eyebrow="SALES / ORDERS" title="Orders" detail="Monitor purchases and payment status from one queue." action={<button className="btn" onClick={()=>q.refetch()}><RefreshCw size={14}/>Refresh</button>}/>
 <QueryState loading={q.isLoading} error={q.error} retry={()=>q.refetch()} empty={!q.data?.length&&!q.isLoading&&!q.error}>{q.data?.length?<DataTable rows={q.data} search={r=>`${r.order_code} ${r.product_name} ${r.customer_name} ${r.status}`} columns={[
 {label:'ORDER',render:r=><span className="mono font-medium">{r.order_code}</span>},{label:'BUYER',render:r=><span className="font-bold">{r.customer_name}<small className="mt-1 block text-[10px] text-muted-foreground">{r.telegram_id}</small></span>},{label:'PRODUCT',render:r=>r.product_name},{label:'AMOUNT',render:r=><span className="mono">{money(r.amount_usdt)}</span>},{label:'PAYMENT',render:r=><span className="text-muted-foreground">{r.payment_method}</span>},{label:'STATUS',render:r=><Status value={r.status}/>},{label:'DELIVERY',render:r=><Status value={r.delivery_status}/>},{label:'PLACED',render:r=><span className="text-muted-foreground">{date(r.created_at)}</span>},{label:'TX / PROVIDER',render:r=><TransactionRef hash={r.transaction_hash} provider={r.provider_order_id}/>},{label:'ACTIONS',render:r=>r.delivery_status==='manual'?<button className="btn btn-primary !px-2.5 !py-1.5 text-[10px]" disabled={markDelivered.isPending} onClick={()=>{if(confirm(`Confirm that you delivered ${r.product_name} for ${r.order_code}?`))markDelivered.mutate({orderId:r.id},{onSuccess:()=>{qc.invalidateQueries({queryKey:API.getListOrdersQueryKey()});qc.invalidateQueries({queryKey:API.getGetDashboardQueryKey()})}})}}>Mark delivered</button>:'—'},
 ]}/>:null}</QueryState></>;
}
function CustomersPage() {
 const q=API.useListCustomers();
 return <><PageTitle eyebrow="PEOPLE / BUYERS" title="Customers" detail="Understand buyer value, order history and referral activity."/>
 <QueryState loading={q.isLoading} error={q.error} retry={()=>q.refetch()} empty={!q.data?.length&&!q.isLoading&&!q.error}>{q.data?.length?<DataTable rows={q.data} search={r=>`${r.first_name} ${r.username??''} ${r.telegram_id}`} columns={[
 {label:'CUSTOMER',render:r=><div className="flex items-center gap-3"><span className="grid h-8 w-8 place-items-center rounded-full bg-accent text-[10px] font-extrabold text-primary">{r.first_name.slice(0,1).toUpperCase()}</span><span className="font-bold">{r.first_name}<small className="mt-1 block text-[10px] text-muted-foreground">{r.username?`@${r.username}`:'No username'}</small></span></div>},{label:'TELEGRAM ID',render:r=><span className="mono">{r.telegram_id}</span>},{label:'ORDERS',render:r=><span className="mono">{r.orders_total}</span>},{label:'LIFETIME SPEND',render:r=><span className="mono">{money(r.spent_usdt)}</span>},{label:'REFERRALS',render:r=><span className="mono">{r.referral_count}</span>},{label:'JOINED',render:r=><span className="text-muted-foreground">{date(r.joined_at)}</span>},{label:'PROFILE',render:r=><Link className="font-bold text-primary hover:underline" href={`/customers/${r.telegram_id}`}>View profile</Link>}
 ]}/>:null}</QueryState></>;
}

function CustomerProfilePage() {
 const [,params]=useRoute('/customers/:customerId');
 const id=Number(params?.customerId??0);
 const q=API.useGetCustomerProfile(id,{query:{enabled:id>0}});
 const d=q.data;
 return <><PageTitle eyebrow="PEOPLE / CUSTOMER PROFILE" title={d?.first_name??'Customer profile'} detail={d?`${d.username?`@${d.username} · `:''}Telegram ID ${d.telegram_id}`:'Purchase history, spending and referral details.'} action={<Link className="btn" href="/customers"><ArrowLeft size={14}/>All customers</Link>}/>
 <QueryState loading={q.isLoading} error={q.error} retry={()=>q.refetch()} empty={!d&&!q.isLoading&&!q.error}>{d&&<><div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"><Stat label="COMPLETED ORDERS" value={String(d.orders_total)} sub="Verified purchases" icon={CreditCard}/><Stat label="LIFETIME SPEND" value={money(d.spent_usdt)} sub="Settled orders only" icon={CircleDollarSign}/><Stat label="REFERRALS" value={String(d.referrals.length)} sub="Direct referrals" icon={Users}/><Stat label="REFERRAL BALANCE" value={money(d.referral_balance_usdt)} sub="Earned from verified orders" icon={ArrowUpRight}/></div>
 <div className="mt-5 grid gap-5 xl:grid-cols-[1.35fr_1fr]"><section><PageTitle eyebrow="CUSTOMER ACTIVITY" title="Purchase history" detail="Orders and payment status recorded for this Telegram account."/><QueryState loading={false} error={null} retry={()=>q.refetch()} empty={!d.orders.length}>{d.orders.length?<DataTable rows={d.orders} search={r=>`${r.order_code} ${r.product_name} ${r.status}`} columns={[{label:'ORDER',render:r=><span className="mono">{r.order_code}</span>},{label:'PRODUCT',render:r=>r.product_name},{label:'AMOUNT',render:r=><span className="mono">{money(r.amount_usdt)}</span>},{label:'STATUS',render:r=><Status value={r.status}/>},{label:'DATE',render:r=>date(r.created_at)}]}/>:null}</QueryState></section>
 <aside className="space-y-5"><section className="surface p-5"><h2 className="m-0 text-sm font-extrabold">Referral details</h2><p className="mb-0 mt-1 text-[10px] text-muted-foreground">Referral rewards are credited only after verified purchases.</p><div className="mt-4 border-t border-border pt-4"><div className="mb-2 text-[9px] font-extrabold tracking-[.12em] text-muted-foreground">REFERRED BY</div>{d.referrer?<Link className="text-xs font-bold text-primary hover:underline" href={`/customers/${d.referrer.telegram_id}`}>{d.referrer.first_name} · {d.referrer.telegram_id}</Link>:<span className="text-xs text-muted-foreground">No referrer recorded</span>}</div><div className="mt-4 border-t border-border pt-4"><div className="mb-3 text-[9px] font-extrabold tracking-[.12em] text-muted-foreground">DIRECT REFERRALS ({d.referral_count})</div>{d.referrals.length?<div className="space-y-2">{d.referrals.map(r=><Link key={r.telegram_id} className="flex items-center justify-between rounded-lg border border-border/70 px-3 py-2 text-xs hover:bg-secondary/40" href={`/customers/${r.telegram_id}`}><span className="font-bold">{r.first_name}{r.username?` · @${r.username}`:''}</span><span className="mono text-muted-foreground">{r.telegram_id}</span></Link>)}</div>:<div className="text-xs text-muted-foreground">No referrals yet.</div>}{d.referral_count>d.referrals.length&&<div className="mt-3 text-[10px] text-muted-foreground">Showing the most recent {d.referrals.length}.</div>}</div></section><section className="surface p-5"><h2 className="m-0 text-sm font-extrabold">Account</h2><div className="mt-4 flex justify-between border-t border-border pt-3 text-xs"><span className="text-muted-foreground">Joined</span><span>{date(d.joined_at)}</span></div><div className="mt-3 flex justify-between text-xs"><span className="text-muted-foreground">Telegram ID</span><span className="mono">{d.telegram_id}</span></div></section></aside></div></>}</QueryState></>;
}

function CouponsPage() {
 const q=API.useListCoupons();const qc=useQueryClient();const create=API.useCreateCoupon();const update=API.useUpdateCoupon();const del=API.useDeleteCoupon();const [modal,setModal]=useState<any>(false);
 const refresh=()=>qc.invalidateQueries({queryKey:API.getListCouponsQueryKey()});
 return <><PageTitle eyebrow="GROWTH / DISCOUNTS" title="Coupons" detail="Create controlled offers and keep an eye on their usage." action={<button className="btn btn-primary" onClick={()=>setModal({})}><Plus size={15}/>Create coupon</button>}/>
 <QueryState loading={q.isLoading} error={q.error} retry={()=>q.refetch()} empty={!q.data?.length&&!q.isLoading&&!q.error}>{q.data?.length?<DataTable rows={q.data} search={r=>r.code} columns={[
 {label:'CODE',render:r=><span className="mono font-medium tracking-wide">{r.code}</span>},{label:'DISCOUNT',render:r=><span className="font-bold">{r.discount_type==='percent'?`${r.discount_value}%`:money(r.discount_value)}</span>},{label:'USES',render:r=><span className="mono">{r.uses}{r.max_uses?` / ${r.max_uses}`:' / ∞'}</span>},{label:'EXPIRES',render:r=>date(r.expires_at)},{label:'STATUS',render:r=><Status value={r.is_active?'Active':'Inactive'}/>},
 {label:'ACTIONS',render:r=><div className="flex gap-1"><button className="btn !px-2.5 !py-1.5 text-[10px]" onClick={()=>setModal(r)}>Edit</button><button className="btn btn-danger !px-2.5 !py-1.5 text-[10px]" onClick={()=>{if(confirm(`Deactivate coupon ${r.code}?`))del.mutate({couponId:r.id},{onSuccess:()=>refresh()})}}>Deactivate</button></div>}
 ]}/>:null}</QueryState>
 {modal!==false&&<FormModal title={modal.id?'Update coupon':'Create coupon'} fields={[
 {name:'code',label:'Coupon code',value:modal.code??'',required:true,hint:'Code is set on creation.'},{name:'discount_type',label:'Discount type',options:['percent','fixed'],value:modal.discount_type??'percent'},
  {name:'discount_value',label:'Discount value',type:'number',value:modal.discount_value??'',required:true},{name:'max_uses',label:'Maximum uses (optional)',type:'number',value:modal.max_uses??''},{name:'expires_at',label:'Expiry date (optional)',type:'date',value:modal.expires_at?.slice(0,10)??''},...(modal.id?[{name:'is_active',label:'Coupon active',type:'checkbox',value:modal.is_active} as Field]:[])
 ]}busy={create.isPending||update.isPending} onClose={()=>setModal(false)} onSubmit={v=>{const done=()=>{setModal(false);refresh()};if(modal.id)update.mutate({couponId:modal.id,data:{discount_type:String(v.discount_type) as 'percent'|'fixed',discount_value:String(v.discount_value),max_uses:v.max_uses?Number(v.max_uses):null,expires_at:String(v.expires_at)||null,is_active:Boolean(v.is_active)}},{onSuccess:done});else{const data:CouponInput={code:String(v.code).trim().toUpperCase(),discount_type:String(v.discount_type) as 'percent'|'fixed',discount_value:String(v.discount_value),max_uses:v.max_uses?Number(v.max_uses):null,expires_at:String(v.expires_at)||null};create.mutate({data},{onSuccess:done})}}}/>}
 </>;
}

function SupportPage() {
 const q=API.useListSupportTickets();const qc=useQueryClient();const reply=API.useReplyToTicket();const [ticket,setTicket]=useState<any>(false);
 return <><PageTitle eyebrow="CARE / INBOX" title="Support" detail="Respond with care. Replies are sent to the linked Telegram conversation." action={<button className="btn" onClick={()=>q.refetch()}><RefreshCw size={14}/>Refresh inbox</button>}/>
 <QueryState loading={q.isLoading} error={q.error} retry={()=>q.refetch()} empty={!q.data?.length&&!q.isLoading&&!q.error}>{q.data?.length?<div className="space-y-3">{q.data.map(t=><article key={t.id} className="surface p-4 md:p-5"><div className="flex flex-wrap items-start justify-between gap-3"><div className="flex items-center gap-3"><div className="grid h-9 w-9 place-items-center rounded-full bg-accent font-bold text-primary">{t.customer_name.slice(0,1).toUpperCase()}</div><div><div className="text-xs font-extrabold">{t.customer_name}<span className="ml-2 mono text-[10px] font-normal text-muted-foreground">{t.telegram_id}</span></div><div className="mt-1 text-[10px] text-muted-foreground">{date(t.created_at)}</div></div></div><div className="flex items-center gap-2"><Status value={t.status}/><button className="btn btn-primary !py-2 text-[10px]" onClick={()=>setTicket(t)}><Send size={13}/>Reply</button></div></div><div className="mt-4 rounded-lg border border-border/70 bg-background/40 p-3"><div className="mb-2 text-[9px] font-extrabold tracking-[.12em] text-muted-foreground">CUSTOMER MESSAGE</div><p className="mb-0 whitespace-pre-wrap text-xs leading-relaxed text-secondary-foreground">{t.message}</p></div>{t.latest_reply&&<div className="mt-2 rounded-lg border border-primary/20 bg-accent/50 p-3"><div className="mb-2 text-[9px] font-extrabold tracking-[.12em] text-primary">LATEST ADMIN REPLY</div><p className="mb-0 whitespace-pre-wrap text-xs leading-relaxed">{t.latest_reply}</p></div>}</article>)}</div>:null}</QueryState>
 {ticket&&<FormModal title={`Reply to ${ticket.customer_name}`} fields={[{name:'message',label:'Your reply',type:'textarea',required:true,hint:'Sent directly to the customer through Telegram.'}]} busy={reply.isPending} submitLabel="Send reply" onClose={()=>setTicket(false)} onSubmit={v=>reply.mutate({ticketId:ticket.id,data:{message:String(v.message).trim()}},{onSuccess:()=>{setTicket(false);qc.invalidateQueries({queryKey:API.getListSupportTicketsQueryKey()})}})}/>}
 </>;
}

function EmojiPage() {
 const q=API.useListCustomEmojis();const qc=useQueryClient();const create=API.useCreateCustomEmoji();const update=API.useUpdateCustomEmoji();const del=API.useDeleteCustomEmoji();const [modal,setModal]=useState<any>(false);const refresh=()=>qc.invalidateQueries({queryKey:API.getListCustomEmojisQueryKey()});
 return <><PageTitle eyebrow="TELEGRAM / ASSETS" title="Emoji library" detail="Store reusable Telegram custom emoji identifiers for product copy." action={<button className="btn btn-primary" onClick={()=>setModal({})}><Plus size={15}/>Add identifier</button>}/>
 <QueryState loading={q.isLoading} error={q.error} retry={()=>q.refetch()} empty={!q.data?.length&&!q.isLoading&&!q.error}>{q.data?.length?<DataTable rows={q.data} search={r=>`${r.label} ${r.emoji_id}`} columns={[
 {label:'LABEL',render:r=><span className="font-bold">{r.label}</span>},{label:'TELEGRAM EMOJI ID',render:r=><span className="mono break-all text-primary">{r.emoji_id}</span>},{label:'ADDED',render:r=>date(r.created_at)},{label:'ACTIONS',render:r=><div className="flex gap-1"><button className="btn !px-2.5 !py-1.5 text-[10px]" onClick={()=>setModal(r)}>Edit</button><button className="btn btn-danger !px-2.5 !py-1.5 text-[10px]" onClick={()=>{if(confirm(`Delete ${r.label}?`))del.mutate({emojiId:r.id},{onSuccess:refresh})}}>Delete</button></div>}
 ]}/>:null}</QueryState>
 {modal!==false&&<FormModal title={modal.id?'Edit emoji identifier':'Add emoji identifier'} fields={[{name:'label',label:'Internal label',value:modal.label,required:true},{name:'emoji_id',label:'Telegram custom emoji ID',value:modal.emoji_id,required:true}]} busy={create.isPending||update.isPending} onClose={()=>setModal(false)} onSubmit={v=>{const data:CustomEmojiInput={label:String(v.label).trim(),emoji_id:String(v.emoji_id).trim()};const done=()=>{setModal(false);refresh()};if(modal.id)update.mutate({emojiId:modal.id,data},{onSuccess:done});else create.mutate({data},{onSuccess:done})}}/>}
 </>;
}

function CampaignsPage() {
 const q=API.useListCampaigns();const qc=useQueryClient();const create=API.useCreateCampaign();const send=API.useSendCampaign();const [modal,setModal]=useState<any>(false);const [result,setResult]=useState<{sent:number;failed:number}|null>(null);
 return <><PageTitle eyebrow="GROWTH / BROADCASTS" title="Campaigns" detail="Prepare reusable messages and review each broadcast response." action={<button className="btn btn-primary" onClick={()=>setModal(true)}><Plus size={15}/>New campaign</button>}/>
 {result&&<div className="mb-4 flex items-center justify-between rounded-xl border border-primary/30 bg-accent px-4 py-3 text-xs"><span className="font-bold">Broadcast result: {result.sent} sent · {result.failed} failed</span><button className="btn btn-quiet !p-1" onClick={()=>setResult(null)} aria-label="Dismiss result"><X size={14}/></button></div>}
 <QueryState loading={q.isLoading} error={q.error} retry={()=>q.refetch()} empty={!q.data?.length&&!q.isLoading&&!q.error}>{q.data?.length?<div className="grid gap-3 lg:grid-cols-2">{q.data.map(c=><article key={c.id} className="surface p-5"><div className="flex items-start justify-between gap-3"><div><h2 className="m-0 text-sm font-extrabold">{c.title}</h2><div className="mt-1 text-[10px] text-muted-foreground">Created {date(c.created_at)}</div></div><div className="flex gap-2"><button className="btn !py-2 text-[10px]" onClick={()=>setModal(c)}>Duplicate</button><button className="btn btn-primary !py-2 text-[10px]" disabled={send.isPending||c.status!=='draft'} onClick={()=>{if(confirm(`Send “${c.title}” to opted-in customers?`))send.mutate({campaignId:c.id},{onSuccess:r=>{setResult(r);qc.invalidateQueries({queryKey:API.getListCampaignsQueryKey()})}})}}><Send size={13}/>{c.status==='draft'?(send.isPending?'Sending…':'Send broadcast'):c.status}</button></div></div>{c.image_url&&<img className="mt-4 max-h-48 w-full rounded-lg object-cover" src={c.image_url} alt="Campaign preview"/>}<p className="mb-0 mt-4 whitespace-pre-wrap rounded-lg bg-background/50 p-3 text-xs leading-relaxed text-secondary-foreground">{c.message}</p>{c.button_text&&c.button_url&&<div className="mt-3 inline-flex rounded-md border border-primary/30 bg-accent px-3 py-2 text-[10px] font-bold text-primary">{c.button_text} → {c.button_url}</div>}<div className="mt-4 text-[10px] text-muted-foreground">{c.sent_count} delivered · {c.failed_count} failed</div></article>)}</div>:null}</QueryState>
 {modal&&<FormModal title="Create campaign" fields={[{name:'title',label:'Internal campaign title',value:modal===true?'':`${modal.title} copy`,required:true},{name:'message',label:'Telegram message',type:'textarea',value:modal===true?'':modal.message,required:true,hint:'Use {{emoji:label}} to insert a saved custom emoji.'},{name:'image_url',label:'Image URL (optional)',value:modal===true?'':modal.image_url??''},{name:'button_text',label:'Button label (optional)',value:modal===true?'':modal.button_text??'',hint:'Provide both a button label and a link, or leave both blank.'},{name:'button_url',label:'Button link (optional)',value:modal===true?'':modal.button_url??''}]} busy={create.isPending} onClose={()=>setModal(false)} onSubmit={v=>{const data:CampaignInput={title:String(v.title).trim(),message:String(v.message).trim(),image_url:String(v.image_url)||null,button_text:String(v.button_text)||null,button_url:String(v.button_url)||null};create.mutate({data},{onSuccess:()=>{setModal(false);qc.invalidateQueries({queryKey:API.getListCampaignsQueryKey()})}})}}/>}
 </>;
}

function PaymentsPage() {
 const q=API.useListPayments();
 return <><PageTitle eyebrow="FINANCE / SETTLEMENTS" title="Payments" detail="A transaction-level view of payment attempts and network confirmation." action={<button className="btn" onClick={()=>q.refetch()}><RefreshCw size={14}/>Refresh</button>}/>
 <QueryState loading={q.isLoading} error={q.error} retry={()=>q.refetch()} empty={!q.data?.length&&!q.isLoading&&!q.error}>{q.data?.length?<DataTable rows={q.data} search={r=>`${r.order_code} ${r.telegram_id} ${r.method} ${r.status}`} columns={[
 {label:'ORDER',render:r=><span className="mono font-bold">{r.order_code}</span>},{label:'CUSTOMER ID',render:r=><span className="mono">{r.telegram_id}</span>},{label:'METHOD',render:r=><span className="text-secondary-foreground">{r.method}</span>},{label:'AMOUNT',render:r=><span className="mono">{money(r.amount)}</span>},{label:'STATUS',render:r=><Status value={r.status}/>},{label:'CONFIRMATIONS',render:r=><span className="mono">{r.confirmations}</span>},{label:'TRANSACTION / PROVIDER',render:r=><TransactionRef hash={r.transaction_hash} provider={r.provider_order_id}/>},{label:'DATE',render:r=>date(r.created_at)}
 ,{label:'DETAILS',render:r=><span className="text-muted-foreground">{r.details??'—'}</span>}
 ]}/>:null}</QueryState></>;
}

function SettingsPage() {
 const q=API.useGetShopSettings();const qc=useQueryClient();const save=API.useUpdateShopSettings();const [message,setMessage]=useState('');
 useEffect(()=>{if(q.data)setMessage('')},[q.data]);
 return <><PageTitle eyebrow="SHOP / CONFIGURATION" title="Settings" detail="Non-secret storefront preferences. Wallet keys and bot credentials are not managed here."/>
 <QueryState loading={q.isLoading} error={q.error} retry={()=>q.refetch()} empty={!q.data&&!q.isLoading&&!q.error}>{q.data&&<form className="surface max-w-3xl p-5 md:p-7" onSubmit={e=>{e.preventDefault();const f=new FormData(e.currentTarget);const data:ShopSettingsInput={shop_name:String(f.get('shop_name')),support_username:String(f.get('support_username'))||null,usdt_wallet:String(f.get('usdt_wallet'))||null,bsc_confirmations:Number(f.get('bsc_confirmations')),referrals_enabled:f.get('referrals_enabled')==='on',referral_reward_percent:String(f.get('referral_reward_percent'))};save.mutate({data},{onSuccess:()=>{setMessage('Settings saved successfully.');qc.invalidateQueries({queryKey:API.getGetShopSettingsQueryKey()})}})}}>
 <div className="mb-6 border-b border-border pb-5"><h2 className="m-0 text-sm font-extrabold">Store identity</h2><p className="mb-0 mt-1 text-[11px] text-muted-foreground">How your shop appears and where buyers can reach you.</p></div>
 <div className="grid gap-4 sm:grid-cols-2"><label className="grid gap-1.5 sm:col-span-2"><span className="text-xs font-bold text-muted-foreground">Shop name</span><input className="field" name="shop_name" defaultValue={q.data.shop_name} required/></label><label className="grid gap-1.5"><span className="text-xs font-bold text-muted-foreground">Support username</span><input className="field" name="support_username" defaultValue={q.data.support_username??''} placeholder="@support"/></label><label className="grid gap-1.5"><span className="text-xs font-bold text-muted-foreground">USDT wallet address</span><input className="field mono" name="usdt_wallet" defaultValue={q.data.usdt_wallet??''}/></label></div>
 <div className="mb-6 mt-8 border-b border-border pb-5"><h2 className="m-0 text-sm font-extrabold">Payments & referrals</h2><p className="mb-0 mt-1 text-[11px] text-muted-foreground">Settle network requirements and referral rewards.</p></div>
 <div className="grid gap-4 sm:grid-cols-2"><label className="grid gap-1.5"><span className="text-xs font-bold text-muted-foreground">BSC confirmations required</span><input className="field" name="bsc_confirmations" type="number" min="1" defaultValue={q.data.bsc_confirmations} required/></label><label className="grid gap-1.5"><span className="text-xs font-bold text-muted-foreground">Referral reward (%)</span><input className="field" name="referral_reward_percent" type="number" step="0.01" defaultValue={q.data.referral_reward_percent} required/></label><label className="flex items-center justify-between rounded-lg border border-border px-3 py-3 sm:col-span-2"><span className="text-xs font-bold">Enable customer referrals</span><input type="checkbox" name="referrals_enabled" defaultChecked={q.data.referrals_enabled} className="h-4 w-4 accent-[hsl(var(--primary))]"/></label><div className="flex items-center justify-between rounded-lg border border-border px-3 py-3 sm:col-span-2"><div><div className="text-xs font-bold">Binance Pay</div><div className="mt-1 text-[10px] text-muted-foreground">Status is provided by shop configuration; this screen does not change it.</div></div><Status value={q.data.binance_pay_enabled?'Enabled':'Disabled'}/></div></div>
 <div className="mt-7 flex flex-wrap items-center justify-between gap-3"><span aria-live="polite" className="text-xs text-primary">{message}</span><button className="btn btn-primary" disabled={save.isPending}>{save.isPending?'Saving…':'Save settings'}</button></div></form>}</QueryState></>;
}

declare global { interface Window { onTelegramAuth?: (user: API.TelegramLogin) => void; } }
function LoginPage() {
 const [loc,setLoc]=useLocation();const login=API.useLoginWithTelegram();const config=API.useGetAdminLoginConfig();const [error,setError]=useState('');
 const botUsername=config.data?.bot_username;
 useEffect(()=>{if(!botUsername)return;window.onTelegramAuth=(user)=>{login.mutate({data:user},{onSuccess:()=>setLoc('/'),onError:()=>setError('Telegram sign-in could not be verified. Please try again.')})};const script=document.createElement('script');script.src='https://telegram.org/js/telegram-widget.js?22';script.async=true;script.setAttribute('data-telegram-login',botUsername);script.setAttribute('data-size','large');script.setAttribute('data-radius','8');script.setAttribute('data-request-access','write');script.setAttribute('data-onauth','onTelegramAuth(user)');const mount=document.getElementById('telegram-login-mount');mount?.appendChild(script);return()=>{window.onTelegramAuth=undefined;script.remove()}},[botUsername,login.mutate,setLoc]);
 return <div className="relative grid min-h-[100dvh] place-items-center overflow-hidden bg-background px-4"><div className="pointer-events-none absolute -right-32 -top-40 h-[520px] w-[520px] rounded-full border border-primary/10"/><div className="pointer-events-none absolute -right-16 -top-24 h-[360px] w-[360px] rounded-full border border-primary/10"/><div className="surface relative w-full max-w-[430px] p-7 md:p-9"><div className="mb-8 flex items-center gap-3"><div className="grid h-11 w-11 place-items-center rounded-xl bg-primary text-background"><Tag size={19}/></div><div><div className="text-sm font-extrabold">digital perks</div><div className="mt-1 text-[9px] font-bold tracking-[.16em] text-muted-foreground">OPERATOR ACCESS</div></div></div><div className="mb-2 text-[9px] font-extrabold tracking-[.2em] text-primary">PRIVATE ADMIN AREA</div><h1 className="m-0 text-2xl font-extrabold tracking-tight">Sign in to your shop.</h1><p className="mb-0 mt-2 text-xs leading-relaxed text-muted-foreground">Use the Telegram account authorized to manage Digital Perks Bot. Your session is verified by Telegram.</p><div className="my-7 h-px bg-border"/><div className="mb-4 flex items-center gap-3 text-[10px] font-bold text-muted-foreground"><span className="grid h-6 w-6 place-items-center rounded-full bg-accent text-primary">1</span>Authenticate securely with Telegram</div><div className="grid min-h-12 place-items-center rounded-lg border border-border bg-background/50 p-3" id="telegram-login-mount">{config.isLoading?<span className="text-center text-[10px] text-muted-foreground">Loading Telegram sign-in…</span>:!botUsername?<span className="text-center text-[10px] text-muted-foreground">Telegram Login is not configured. Set TELEGRAM_BOT_USERNAME in the service environment.</span>:null}</div>{login.isPending&&<div className="mt-3 animate-pulse text-center text-xs text-muted-foreground">Verifying secure session…</div>}{error&&<p role="alert" className="mt-3 text-xs text-destructive">{error}</p>}<div className="mt-6 flex items-center gap-2 text-[10px] text-muted-foreground"><ShieldCheck size={14} className="text-primary"/> No password stored here. Telegram verifies your identity.</div><Link className="mt-5 inline-block text-[10px] font-bold text-primary hover:underline" href="/">Return to dashboard</Link></div></div>;
}

function AuthGate() {
 const session=API.useGetAdminSession();const [location]=useLocation();
 if(location==='/login')return <LoginPage/>;
 if(session.isLoading)return <div className="grid min-h-[100dvh] place-items-center bg-background"><div className="w-[280px] space-y-3"><div className="h-8 animate-pulse rounded bg-card"/><div className="h-16 animate-pulse rounded bg-card"/><div className="h-16 animate-pulse rounded bg-card"/></div></div>;
 if(session.error)return <div className="grid min-h-[100dvh] place-items-center bg-background p-5"><div className="surface max-w-md p-7 text-center"><div className="mb-4 grid h-10 w-10 place-items-center rounded-full bg-destructive/10 text-destructive mx-auto"><RefreshCw size={17}/></div><h1 className="m-0 text-lg font-extrabold">Session check unavailable</h1><p className="mb-5 mt-2 text-xs leading-relaxed text-muted-foreground">The admin service could not confirm your access. Try again before signing in.</p><button className="btn btn-primary" onClick={()=>session.refetch()}>Retry session check</button></div></div>;
 if(!session.data?.authenticated)return <LoginPage/>;
 return <Shell><Switch><Route path="/" component={Overview}/><Route path="/products" component={ProductsPage}/><Route path="/categories" component={CategoriesPage}/><Route path="/orders" component={OrdersPage}/><Route path="/customers/:customerId" component={CustomerProfilePage}/><Route path="/customers" component={CustomersPage}/><Route path="/coupons" component={CouponsPage}/><Route path="/support" component={SupportPage}/><Route path="/emoji-library" component={EmojiPage}/><Route path="/campaigns" component={CampaignsPage}/><Route path="/payments" component={PaymentsPage}/><Route path="/settings" component={SettingsPage}/><Route component={NotFound}/></Switch></Shell>;
}
function Router() { const [location]=useLocation();return <ErrorBoundary resetKey={location}><AuthGate/></ErrorBoundary>; }
function App() { return <QueryClientProvider client={queryClient}><TooltipProvider><WouterRouter base={import.meta.env.BASE_URL.replace(/\/$/,'')}><Router/></WouterRouter><Toaster/></TooltipProvider></QueryClientProvider>; }
export default App;
