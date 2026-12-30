import os
import json
import random
import asyncio
from datetime import datetime
from threading import Thread
import discord
from discord import app_commands
from discord.ext import commands
from flask import Flask

app = Flask(__name__)

@app.route("/")
def home():
    return "Bot is running!"

def keep_alive():
    port = int(os.environ.get("PORT", 10000))
    t = Thread(target=lambda: app.run(host="0.0.0.0", port=port))
    t.daemon = True
    t.start()

DATA_FILE = "bot_data.json"
DEFAULT_DATA = {
    "ticket": {"title": "お問い合わせ", "desc": "下のボタンからチケットを作成してください。", "q1": "ご用件", "q2": "詳細", "cat": None, "role": None},
    "status": {"cur": "🟢 対応可能", "note": "通常通り対応しております。"},
    "gacha": {"items": [{"name": "SSR 大当たり", "w": 5}, {"name": "SR 当たり", "w": 15}, {"name": "R 参加賞", "w": 30}, {"name": "N ハズレ", "w": 50}]},
    "vending": {"products": {}, "cat": None, "role": None, "msg": "{user} 様、ご購入ありがとうございます！\n商品：**{product}**", "log": None},
    "review": {"ch": None, "count": 0}
}

def load_data():
    if not os.path.exists(DATA_FILE):
        save_data(DEFAULT_DATA)
        return json.loads(json.dumps(DEFAULT_DATA))
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        for k, v in DEFAULT_DATA.items():
            if k not in d:
                d[k] = v
        return d
    except Exception:
        return json.loads(json.dumps(DEFAULT_DATA))

def save_data(d):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)

db = load_data()

class TicketModal(discord.ui.Modal, title="チケット作成"):
    def __init__(self):
        super().__init__()
        self.q1 = discord.ui.TextInput(label=db["ticket"]["q1"][:45], required=True, max_length=100)
        self.q2 = discord.ui.TextInput(label=db["ticket"]["q2"][:45], style=discord.TextStyle.paragraph, required=False, max_length=1000)
        self.add_item(self.q1)
        self.add_item(self.q2)

    async def on_submit(self, it: discord.Interaction):
        await it.response.defer(ephemeral=True)
        g = it.guild
        cat = g.get_channel(db["ticket"]["cat"]) if db["ticket"]["cat"] else None
        role = g.get_role(db["ticket"]["role"]) if db["ticket"]["role"] else None
        ow = {
            g.default_role: discord.PermissionOverwrite(view_channel=False),
            it.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            g.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True)
        }
        if role:
            ow[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        ch = await g.create_text_channel(name=f"ticket-{it.user.name}"[:30], category=cat, overwrites=ow)
        emb = discord.Embed(title="🎫 新規チケット", description=f"{it.user.mention} 様が作成しました。", color=discord.Color.blue(), timestamp=datetime.now())
        emb.add_field(name=db["ticket"]["q1"], value=self.q1.value, inline=False)
        if self.q2.value:
            emb.add_field(name=db["ticket"]["q2"], value=self.q2.value, inline=False)
        emb.add_field(name="対応状況", value=f"{db['status']['cur']} ({db['status']['note']})", inline=False)
        await ch.send(content=f"{it.user.mention} {role.mention if role else ''}", embed=emb, view=TicketCtrlView())
        await it.followup.send(f"✅ 作成完了: {ch.mention}", ephemeral=True)

class TicketPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="チケットを作成", style=discord.ButtonStyle.primary, emoji="🎫", custom_id="aio_t_create")
    async def create(self, it: discord.Interaction, btn: discord.ui.Button):
        await it.response.send_modal(TicketModal())

class TicketCtrlView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="担当する", style=discord.ButtonStyle.success, emoji="🙋", custom_id="aio_t_claim")
    async def claim(self, it: discord.Interaction, btn: discord.ui.Button):
        await it.response.send_message(embed=discord.Embed(description=f"✅ {it.user.mention} が担当になりました。", color=discord.Color.green()))

    @discord.ui.button(label="閉じる", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="aio_t_close")
    async def close(self, it: discord.Interaction, btn: discord.ui.Button):
        await it.response.send_message("🔒 5秒後に削除します...")
        await asyncio.sleep(5)
        await it.channel.delete()

def status_embed():
    s = db["status"]
    col = discord.Color.gold() if "🟡" in s["cur"] else (discord.Color.red() if "🔴" in s["cur"] else discord.Color.green())
    emb = discord.Embed(title="📡 スタッフ対応状況", description=f"### {s['cur']}\n**備考:** {s['note']}", color=col, timestamp=datetime.now())
    return emb

class StatusView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def set_st(self, it: discord.Interaction, c: str, n: str):
        if not it.user.guild_permissions.manage_messages:
            return await it.response.send_message("❌ スタッフのみ操作可能です。", ephemeral=True)
        db["status"] = {"cur": c, "note": n}
        save_data(db)
        await it.response.edit_message(embed=status_embed(), view=self)

    @discord.ui.button(label="対応可能", style=discord.ButtonStyle.success, emoji="🟢", custom_id="aio_s_ok")
    async def ok(self, it: discord.Interaction, btn: discord.ui.Button):
        await self.set_st(it, "🟢 対応可能", "すぐに対応可能です！")

    @discord.ui.button(label="少し遅れます", style=discord.ButtonStyle.secondary, emoji="🟡", custom_id="aio_s_slow")
    async def slow(self, it: discord.Interaction, btn: discord.ui.Button):
        await self.set_st(it, "🟡 少し遅れます", "順番に対応しているためお時間をいただく場合があります。")

    @discord.ui.button(label="対応不可", style=discord.ButtonStyle.danger, emoji="🔴", custom_id="aio_s_ng")
    async def ng(self, it: discord.Interaction, btn: discord.ui.Button):
        await self.set_st(it, "🔴 対応不可", "現在対応時間外です。")

class GachaView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="ガチャを回す！", style=discord.ButtonStyle.primary, emoji="🎰", custom_id="aio_gacha")
    async def roll(self, it: discord.Interaction, btn: discord.ui.Button):
        items = db["gacha"]["items"]
        if not items:
            return await it.response.send_message("⚠️ 景品が未設定です。", ephemeral=True)
        res = random.choices([i["name"] for i in items], weights=[i["w"] for i in items], k=1)[0]
        emb = discord.Embed(title="🎰 ガチャ結果！", description=f"{it.user.mention} さんの結果：\n\n🎉 **【 {res} 】** 🎉", color=discord.Color.purple(), timestamp=datetime.now())
        await it.response.send_message(embed=emb)

class VerifyView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="認証する", style=discord.ButtonStyle.success, emoji="✅", custom_id="aio_verify")
    async def verify(self, it: discord.Interaction, btn: discord.ui.Button):
        rid = None
        if it.message.embeds and it.message.embeds[0].footer.text and "RoleID:" in it.message.embeds[0].footer.text:
            try:
                rid = int(it.message.embeds[0].footer.text.split("RoleID:")[1].strip())
            except ValueError:
                pass
        role = it.guild.get_role(rid) if rid else None
        if not role:
            return await it.response.send_message("⚠️ ロールが見つかりません。", ephemeral=True)
        if role in it.user.roles:
            return await it.response.send_message("✅ すでに認証済みです！", ephemeral=True)
        try:
            await it.user.add_roles(role)
            await it.response.send_message(f"🎉 認証完了！ **{role.name}** を付与しました。", ephemeral=True)
        except discord.Forbidden:
            await it.response.send_message("❌ BOTのロールを付与ロールより上に移動してください。", ephemeral=True)

def vending_embed():
    prods = db["vending"]["products"]
    emb = discord.Embed(title="🏪 自動販売機パネル", description="下のボタンから商品を選んで購入チケットを作成できます。", color=discord.Color.teal())
    if not prods:
        emb.add_field(name="商品一覧", value="現在商品はありません。", inline=False)
    else:
        for k, v in prods.items():
            st = f"在庫: {v['stock']}個" if v["stock"] >= 0 else "在庫: 無制限"
            emb.add_field(name=f"📦 {k} — {v['price']}", value=f"{v['desc']} ({st})", inline=False)
    emb.set_footer(text=f"対応状況: {db['status']['cur']}")
    return emb

class VendingSelect(discord.ui.Select):
    def __init__(self):
        opts = []
        for k, v in list(db["vending"]["products"].items())[:25]:
            if v["stock"] != 0:
                opts.append(discord.SelectOption(label=f"{k} ({v['price']})"[:100], value=k[:100], description=v["desc"][:100]))
        if not opts:
            opts.append(discord.SelectOption(label="購入可能な商品がありません", value="none"))
        super().__init__(placeholder="商品を選択してください...", options=opts)

    async def callback(self, it: discord.Interaction):
        pname = self.values[0]
        prods = db["vending"]["products"]
        if pname == "none" or pname not in prods or prods[pname]["stock"] == 0:
            return await it.response.send_message("❌ 購入できません。", ephemeral=True)
        await it.response.defer(ephemeral=True)
        if prods[pname]["stock"] > 0:
            prods[pname]["stock"] -= 1
            save_data(db)
        g = it.guild
        vc = db["vending"]
        cat = g.get_channel(vc["cat"]) if vc["cat"] else None
        role = g.get_role(vc["role"]) if vc["role"] else None
        ow = {
            g.default_role: discord.PermissionOverwrite(view_channel=False),
            it.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            g.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True)
        }
        if role:
                    ow[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        ch = await g.create_text_channel(name=f"buy-{it.user.name}"[:30], category=cat, overwrites=ow)
        msg = vc["msg"].format(user=it.user.mention, product=pname)
        emb = discord.Embed(title="🛒 購入チケット", description=msg, color=discord.Color.teal(), timestamp=datetime.now())
        emb.add_field(name="商品", value=pname, inline=True)
        emb.add_field(name="価格", value=prods[pname]["price"], inline=True)
        await ch.send(content=f"{it.user.mention} {role.mention if role else ''}", embed=emb, view=TicketCtrlView())
        await it.followup.send(f"✅ 購入チケットを作成しました: {ch.mention}", ephemeral=True)

class VendingSelectView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=60)
        self.add_item(VendingSelect())

class VendingView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="商品を購入する", style=discord.ButtonStyle.success, emoji="🛒", custom_id="aio_v_buy")
    async def buy(self, it: discord.Interaction, btn: discord.ui.Button):
        if not db["vending"]["products"]:
            return await it.response.send_message("⚠️ 販売中の商品がありません。", ephemeral=True)
        await it.response.send_message("商品を選んでください：", view=VendingSelectView(), ephemeral=True)

    @discord.ui.button(label="更新", style=discord.ButtonStyle.secondary, emoji="🔄", custom_id="aio_v_ref")
    async def ref(self, it: discord.Interaction, btn: discord.ui.Button):
        await it.response.edit_message(embed=vending_embed(), view=self)

class ReviewModal(discord.ui.Modal, title="実績・レビュー投稿"):
    item = discord.ui.TextInput(label="購入した商品・サービス名", required=True, max_length=100)
    rate = discord.ui.TextInput(label="評価（1〜5の数字）", placeholder="5", required=True, max_length=1)
    text = discord.ui.TextInput(label="感想・コメント", style=discord.TextStyle.paragraph, required=True, max_length=500)

    async def on_submit(self, it: discord.Interaction):
        try:
            n = max(1, min(5, int(self.rate.value)))
        except ValueError:
            n = 5
        db["review"]["count"] += 1
        cnt = db["review"]["count"]
        save_data(db)
        ch = it.guild.get_channel(db["review"]["ch"]) if db["review"]["ch"] else it.channel
        if not ch:
            ch = it.channel
        emb = discord.Embed(title=f"🏆 実績報告 #{cnt}", color=discord.Color.gold(), timestamp=datetime.now())
        emb.set_author(name=it.user.display_name, icon_url=it.user.display_avatar.url)
        emb.add_field(name="内容", value=self.item.value, inline=True)
        emb.add_field(name="評価", value="⭐" * n, inline=True)
        emb.add_field(name="コメント", value=self.text.value, inline=False)
        emb.set_footer(text=f"累計実績数: {cnt}件")
        await ch.send(embed=emb)
        await it.response.send_message(f"✅ 実績を投稿しました！（累計 {cnt} 件目）", ephemeral=True)

class ReviewView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="実績を投稿する", style=discord.ButtonStyle.primary, emoji="✍️", custom_id="aio_review")
    async def post(self, it: discord.Interaction, btn: discord.ui.Button):
        await it.response.send_modal(ReviewModal())

class SuperBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        super().__init__(command_prefix="!", intents=intents)

    async def setup_hook(self):
        for v in [TicketPanelView(), TicketCtrlView(), StatusView(), GachaView(), VerifyView(), VendingView(), ReviewView()]:
            self.add_view(v)
        await self.tree.sync()

bot = SuperBot()

@bot.event
async def on_ready():
    print(f"ログイン完了: {bot.user}")

@bot.tree.command(name="チケット設定", description="チケットの設定を変更します")
@app_commands.default_permissions(administrator=True)
async def t_cfg(it: discord.Interaction, タイトル: str = None, 説明文: str = None, 質問1: str = None, 質問2: str = None, カテゴリー: discord.CategoryChannel = None, スタッフロール: discord.Role = None):
    if タイトル: db["ticket"]["title"] = タイトル
    if 説明文: db["ticket"]["desc"] = 説明文
    if 質問1: db["ticket"]["q1"] = 質問1
    if 質問2: db["ticket"]["q2"] = 質問2
    if カテゴリー: db["ticket"]["cat"] = カテゴリー.id
    if スタッフロール: db["ticket"]["role"] = スタッフロール.id
    save_data(db)
    await it.response.send_message("✅ チケット設定を保存しました。", ephemeral=True)

@bot.tree.command(name="チケットパネル設置", description="チケットパネルを設置します")
@app_commands.default_permissions(administrator=True)
async def t_panel(it: discord.Interaction):
    emb = discord.Embed(title=f"🎫 {db['ticket']['title']}", description=db["ticket"]["desc"], color=discord.Color.blue())
    await it.channel.send(embed=emb, view=TicketPanelView())
    await it.response.send_message("✅ 設置しました。", ephemeral=True)

@bot.tree.command(name="対応状況パネル設置", description="対応状況パネルを設置します")
@app_commands.default_permissions(administrator=True)
async def s_panel(it: discord.Interaction):
    await it.channel.send(embed=status_embed(), view=StatusView())
    await it.response.send_message("✅ 設置しました。", ephemeral=True)

@bot.tree.command(name="ガチャ景品追加", description="ガチャ景品を追加します")
@app_commands.default_permissions(administrator=True)
async def g_add(it: discord.Interaction, 景品名: str, 重み: int = 10):
    db["gacha"]["items"].append({"name": 景品名, "w": max(1, 重み)})
    save_data(db)
    await it.response.send_message(f"✅ 追加しました: {景品名}", ephemeral=True)

@bot.tree.command(name="ガチャ景品リセット", description="ガチャ景品を全削除します")
@app_commands.default_permissions(administrator=True)
async def g_reset(it: discord.Interaction):
    db["gacha"]["items"] = []
    save_data(db)
    await it.response.send_message("🗑️ リセットしました。", ephemeral=True)

@bot.tree.command(name="ガチャパネル設置", description="ガチャパネルを設置します")
@app_commands.default_permissions(administrator=True)
async def g_panel(it: discord.Interaction, タイトル: str = "運試しガチャ", 説明文: str = "下のボタンを押してガチャを回そう！"):
    emb = discord.Embed(title=f"🎰 {タイトル}", description=説明文, color=discord.Color.purple())
    items = db["gacha"]["items"]
    if items:
        tw = sum(i["w"] for i in items)
        emb.add_field(name="ラインナップ", value="\n".join([f"・{i['name']} ({round(i['w']/tw*100,1)}%)" for i in items]), inline=False)
    await it.channel.send(embed=emb, view=GachaView())
    await it.response.send_message("✅ 設置しました。", ephemeral=True)

@bot.tree.command(name="認証パネル設置", description="認証パネルを設置します")
@app_commands.default_permissions(administrator=True)
async def v_panel(it: discord.Interaction, 付与ロール: discord.Role, タイトル: str = "メンバー認証", 説明文: str = "下のボタンを押して認証してください。", 画像url: str = None):
    emb = discord.Embed(title=f"✅ {タイトル}", description=説明文, color=discord.Color.green())
    if 画像url: emb.set_image(url=画像url)
    emb.set_footer(text=f"RoleID: {付与ロール.id}")
    await it.channel.send(embed=emb, view=VerifyView())
    await it.response.send_message("✅ 設置しました。", ephemeral=True)

@bot.tree.command(name="自販機設定", description="自販機の設定を変更します")
@app_commands.default_permissions(administrator=True)
async def vd_cfg(it: discord.Interaction, カテゴリー: discord.CategoryChannel = None, スタッフロール: discord.Role = None, 開始メッセージ: str = None, 実績チャンネル: discord.TextChannel = None):
    if カテゴリー: db["vending"]["cat"] = カテゴリー.id
    if スタッフロール: db["vending"]["role"] = スタッフロール.id
    if 開始メッセージ: db["vending"]["msg"] = 開始メッセージ
    if 実績チャンネル: db["vending"]["log"] = 実績チャンネル.id
    save_data(db)
    await it.response.send_message("✅ 自販機設定を保存しました。", ephemeral=True)

@bot.tree.command(name="自販機商品追加", description="自販機に商品を追加します（在庫-1で無制限）")
@app_commands.default_permissions(administrator=True)
async def vd_add(it: discord.Interaction, 商品名: str, 価格: str, 説明: str, 在庫数: int = -1):
    db["vending"]["products"][商品名] = {"price": 価格, "desc": 説明, "stock": 在庫数}
    save_data(db)
    await it.response.send_message(f"✅ 追加しました: {商品名}", ephemeral=True)

@bot.tree.command(name="自販機商品削除", description="自販機から商品を削除します")
@app_commands.default_permissions(administrator=True)
async def vd_del(it: discord.Interaction, 商品名: str):
    if 商品名 in db["vending"]["products"]:
        del db["vending"]["products"][商品名]
        save_data(db)
        await it.response.send_message(f"🗑️ 削除しました: {商品名}", ephemeral=True)
    else:
        await it.response.send_message("❌ 商品が見つかりません。", ephemeral=True)

@bot.tree.command(name="自販機パネル設置", description="自販機パネルを設置します")
@app_commands.default_permissions(administrator=True)
async def vd_panel(it: discord.Interaction):
    await it.channel.send(embed=vending_embed(), view=VendingView())
    await it.response.send_message("✅ 設置しました。", ephemeral=True)

@bot.tree.command(name="取引完了dm送信", description="購入者にDMを送り実績チャンネルに記録します")
@app_commands.default_permissions(administrator=True)
async def dm_send(it: discord.Interaction, 相手ユーザー: discord.Member, 商品名: str, メッセージ: str):
    await it.response.defer(ephemeral=True)
    st = "✅ DM送信完了"
    try:
        emb = discord.Embed(title="🎁 商品のお届け", description=メッセージ, color=discord.Color.teal(), timestamp=datetime.now())
        emb.add_field(name="商品", value=商品名)
        await 相手ユーザー.send(embed=emb)
    except discord.Forbidden:
        st = "⚠️ DM送信失敗（相手の受信設定）"
    if db["vending"]["log"]:
        lch = it.guild.get_channel(db["vending"]["log"])
        if lch:
            await lch.send(embed=discord.Embed(title="📦 購入実績記録", description=f"**購入者:** {相手ユーザー.mention}\n**商品:** {商品名}", color=discord.Color.green(), timestamp=datetime.now()))
    await it.followup.send(f"{st}\n記録処理も完了しました。", ephemeral=True)

@bot.tree.command(name="実績パネル設置", description="実績・レビュー投稿パネルを設置します")
@app_commands.default_permissions(administrator=True)
async def r_panel(it: discord.Interaction, 投稿先チャンネル: discord.TextChannel = None, タイトル: str = "実績・レビュー投稿", 説明文: str = "下のボタンから実績・感想を投稿できます！"):
    if 投稿先チャンネル:
        db["review"]["ch"] = 投稿先チャンネル.id
        save_data(db)
    emb = discord.Embed(title=f"🏆 {タイトル}", description=説明文, color=discord.Color.gold())
    emb.add_field(name="累計実績数", value=f"**{db['review']['count']} 件**")
    await it.channel.send(embed=emb, view=ReviewView())
    await it.response.send_message("✅ 設置しました。", ephemeral=True)

if __name__ == "__main__":
    keep_alive()
    token = os.environ.get("DISCORD_TOKEN")
    if token:
        bot.run(token)

