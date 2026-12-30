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
    return "All-in-One Super Bot is running!"

def run_flask():
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

def keep_alive():
    t = Thread(target=run_flask)
    t.daemon = True
    t.start()

DATA_FILE = "bot_data.json"

DEFAULT_DATA = {
    "ticket_config": {
        "title": "お問い合わせ・サポート",
        "description": "下のボタンを押してチケットを作成してください。",
        "modal_title": "お問い合わせ内容の入力",
        "question1": "ご用件を教えてください",
        "question2": "詳細・補足があれば入力してください",
        "category_id": None,
        "staff_role_id": None
    },
    "status": {
        "current": "🟢 対応可能",
        "note": "通常通り対応しております。"
    },
    "gacha": {
        "items": [
            {"name": "SSR 大当たり券", "weight": 5},
            {"name": "SR 当たり券", "weight": 15},
            {"name": "R 参加賞", "weight": 30},
            {"name": "N ハズレ", "weight": 50}
        ]
    },
    "vending": {
        "products": {},
        "category_id": None,
        "staff_role_id": None,
        "welcome_message": "{user} 様、ご購入ありがとうございます！\n商品：**{product}**\nスタッフの対応をお待ちください。",
        "log_channel_id": None
    },
    "review": {
        "channel_id": None,
        "count": 0
    }
}

def load_data():
    if not os.path.exists(DATA_FILE):
        save_data(DEFAULT_DATA)
        return json.loads(json.dumps(DEFAULT_DATA))
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        for k, v in DEFAULT_DATA.items():
            if k not in data:
                data[k] = v
            elif isinstance(v, dict):
                for sub_k, sub_v in v.items():
                    if sub_k not in data[k]:
                        data[k][sub_k] = sub_v
        return data
    except Exception:
        return json.loads(json.dumps(DEFAULT_DATA))

def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

bot_data = load_data()

class TicketCreateModal(discord.ui.Modal):
    def __init__(self):
        cfg = bot_data["ticket_config"]
        super().__init__(title=cfg.get("modal_title", "お問い合わせ")[:45])
        self.q1 = discord.ui.TextInput(label=cfg.get("question1", "ご用件")[:45], style=discord.TextStyle.short, required=True, max_length=100)
        self.q2 = discord.ui.TextInput(label=cfg.get("question2", "詳細")[:45], style=discord.TextStyle.paragraph, required=False, max_length=1000)
        self.add_item(self.q1)
        self.add_item(self.q2)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        guild = interaction.guild
        cfg = bot_data["ticket_config"]
        category = guild.get_channel(cfg["category_id"]) if cfg.get("category_id") else None
        staff_role = guild.get_role(cfg["staff_role_id"]) if cfg.get("staff_role_id") else None
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True)
        }
        if staff_role:
            overwrites[staff_role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        channel_name = f"ticket-{interaction.user.name}"[:30]
        channel = await guild.create_text_channel(name=channel_name, category=category, overwrites=overwrites)
        embed = discord.Embed(title="🎫 新規チケット", description=f"{interaction.user.mention} 様がチケットを作成しました。", color=discord.Color.blue(), timestamp=datetime.now())
        embed.add_field(name=cfg.get("question1", "ご用件"), value=self.q1.value, inline=False)
        if self.q2.value:
            embed.add_field(name=cfg.get("question2", "詳細"), value=self.q2.value, inline=False)
        embed.add_field(name="現在の対応状況", value=f"{bot_data['status']['current']}（{bot_data['status']['note']}）", inline=False)
        mention_text = f"{interaction.user.mention} {staff_role.mention if staff_role else ''}"
        await channel.send(content=mention_text, embed=embed, view=TicketControlView())
        await interaction.followup.send(f"✅ チケットを作成しました: {channel.mention}", ephemeral=True)

class TicketPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="チケットを作成", style=discord.ButtonStyle.primary, emoji="🎫", custom_id="allinone_ticket_create")
    async def create_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(TicketCreateModal())

class TicketControlView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="担当する", style=discord.ButtonStyle.success, emoji="🙋", custom_id="allinone_ticket_claim")
    async def claim_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(description=f"✅ {interaction.user.mention} がこのチケットの担当になりました。", color=discord.Color.green())
        await interaction.response.send_message(embed=embed)

    @discord.ui.button(label="チケットを閉じる", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="allinone_ticket_close")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("🔒 5秒後にこのチャンネルを削除します...")
        await asyncio.sleep(5)
        await interaction.channel.delete()

def build_status_embed():
    st = bot_data["status"]
    color = discord.Color.green()
    if "遅れ" in st["current"] or "🟡" in st["current"]:
        color = discord.Color.gold()
    elif "不可" in st["current"] or "🔴" in st["current"]:
        color = discord.Color.red()
    embed = discord.Embed(title="📡 現在のスタッフ対応状況", description=f"### {st['current']}\n**備考:** {st['note']}", color=color, timestamp=datetime.now())
    embed.set_footer(text="運営スタッフは下のボタンから状況を切り替えられます")
    return embed

class StatusPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def update_status(self, interaction: discord.Interaction, status_text: str, default_note: str):
        if not interaction.user.guild_permissions.manage_messages:
            await interaction.response.send_message("❌ このボタンは運営スタッフのみ操作できます。", ephemeral=True)
            return
        bot_data["status"]["current"] = status_text
        bot_data["status"]["note"] = default_note
        save_data(bot_data)
        await interaction.response.edit_message(embed=build_status_embed(), view=self)

    @discord.ui.button(label="対応可能", style=discord.ButtonStyle.success, emoji="🟢", custom_id="allinone_status_ok")
    async def status_ok(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.update_status(interaction, "🟢 対応可能", "すぐに対応可能です！")

    @discord.ui.button(label="少し遅れます", style=discord.ButtonStyle.secondary, emoji="🟡", custom_id="allinone_status_slow")
    async def status_slow(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.update_status(interaction, "🟡 少し遅れます", "順番に対応しているためお時間をいただく場合があります。")

    @discord.ui.button(label="対応不可", style=discord.ButtonStyle.danger, emoji="🔴", custom_id="allinone_status_ng")
    async def status_ng(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.update_status(interaction, "🔴 対応不可", "現在スタッフ不在のため対応時間外です。")

class GachaPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="ガチャを回す！", style=discord.ButtonStyle.primary, emoji="🎰", custom_id="allinone_gacha_roll")
    async def roll_gacha(self, interaction: discord.Interaction, button: discord.ui.Button):
        items = bot_data["gacha"]["items"]
        if not items:
            await interaction.response.send_message("⚠️ ガチャの景品が設定されていません。", ephemeral=True)
            return
        names = [i["name"] for i in items]
        weights = [i["weight"] for i in items]
        result = random.choices(names, weights=weights, k=1)[0]
        embed = discord.Embed(title="🎰 ガチャ結果！", description=f"{interaction.user.mention} さんの結果は…\n\n🎉 **【 {result} 】** 🎉", color=discord.Color.purple(), timestamp=datetime.now())
        await interaction.response.send_message(embed=embed)

class VerifyPanelView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="認証する", style=discord.ButtonStyle.success, emoji="✅", custom_id="allinone_verify_btn")
    async def verify_user(self, interaction: discord.Interaction, button: discord.ui.Button):
        role_id = None
        if interaction.message.embeds and interaction.message.embeds[0].footer.text:
            footer_text = interaction.message.embeds[0].footer.text
            if "RoleID:" in footer_text:
                try:
                    role_id = int(footer_text.split("RoleID:")[1].strip())
                except ValueError:
                    pass
        if not role_id:
            await interaction.response.send_message("⚠️ 付与するロール情報が見つかりません。", ephemeral=True)
            return
        role = interaction.guild.get_role(role_id)
        if not role:
            await interaction.response.send_message("⚠️ 指定されたロールがサーバーに存在しません。", ephemeral=True)
            return
        if role in interaction.user.roles:
            await interaction.response.send_message("✅ すでに認証済みです！", ephemeral=True)
            return
        try:
            await interaction.user.add_roles(role)
