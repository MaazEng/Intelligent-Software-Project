from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import extract
from datetime import datetime
import statistics, calendar
from collections import defaultdict
import uuid

app = Flask(__name__)
app.secret_key = "supersecret"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///splitwise.db"
db = SQLAlchemy(app)

# ---------------- MODELS ----------------
class Group(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    code = db.Column(db.String(50), unique=True)
    members = db.relationship("Member", backref="group", lazy=True)
    expenses = db.relationship("Expense", backref="group", lazy=True)


class Member(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    group_id = db.Column(db.Integer, db.ForeignKey("group.id"), nullable=False)


class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    description = db.Column(db.String(200))
    amount = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    group_id = db.Column(db.Integer, db.ForeignKey("group.id"), nullable=False)
    payer_id = db.Column(db.Integer, db.ForeignKey("member.id"), nullable=False)
    payer = db.relationship("Member", backref="expenses")

# ---------------- HELPERS ----------------
def calculate_balances_and_settlements(group):
    balances = {m.name: 0.0 for m in group.members}
    if not group.members:
        return balances, []

    total_amount = sum(e.amount for e in group.expenses)
    share = total_amount / len(group.members) if group.members else 0

    for e in group.expenses:
        balances[e.payer.name] += e.amount
    for m in balances:
        balances[m] -= share

    creditors = [(m, bal) for m, bal in balances.items() if bal > 0]
    debtors = [(m, -bal) for m, bal in balances.items() if bal < 0]
    creditors.sort(key=lambda x: -x[1])
    debtors.sort(key=lambda x: -x[1])

    settlements = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        debtor, debt_amt = debtors[i]
        creditor, cred_amt = creditors[j]
        settle_amt = min(debt_amt, cred_amt)
        settlements.append({
            "from_member": debtor,
            "to_member": creditor,
            "amount": settle_amt
        })
        debt_amt -= settle_amt
        cred_amt -= settle_amt
        if debt_amt == 0:
            i += 1
        else:
            debtors[i] = (debtor, debt_amt)
        if cred_amt == 0:
            j += 1
        else:
            creditors[j] = (creditor, cred_amt)
    return balances, settlements


def detect_anomaly(group, category, new_amount):
    values = [float(e.amount) for e in group.expenses if e.category == category]
    if len(values) < 3:
        return False, None
    mean = statistics.mean(values)
    std_dev = statistics.pstdev(values)
    threshold = mean + 2 * std_dev
    if new_amount > threshold:
        return True, threshold
    return False, threshold


def get_monthly_insights(group, year=None, month=None):
    if not year:
        year = datetime.utcnow().year
    if not month:
        month = datetime.utcnow().month

    expenses = Expense.query.filter_by(group_id=group.id) \
        .filter(extract("year", Expense.created_at) == year) \
        .filter(extract("month", Expense.created_at) == month).all()

    total_amount = sum(float(e.amount) for e in expenses)
    if total_amount == 0:
        return [], "No expenses this month."

    category_sums = defaultdict(float)
    for e in expenses:
        cat = e.category or "Other"
        category_sums[cat] += float(e.amount)

    insights = []
    for cat, amt in category_sums.items():
        perc = (amt / total_amount) * 100
        insights.append({"category": cat, "amount": amt, "percentage": perc})

    insights.sort(key=lambda x: x["percentage"], reverse=True)

    top_cat = insights[0]["category"]
    top_perc = insights[0]["percentage"]
    month_name = calendar.month_name[month]
    summary_line = f"This month ({month_name}), most money went to {top_cat} ({top_perc:.0f}%)."

    return insights, summary_line


# -------- CATEGORY DETECTOR (NEW) --------
def auto_categorize(description):
    desc = description.lower()

    # Food related
    food_keywords = ["food", "khana", "burger", "pizza", "biryani", "meal", "dinner", "lunch", "snack", "chai", "coffee", "breakfast", "restaurant", "cafe" , "paratha", "roti", "sabzi", "dal", "rice", "paneer", "sandwich" , "fries", "samosa", "pakora", "momos", "kebab", "shawarma", "roll", "juice", "cola", "soda", "dessert", "ice cream", "cake", "pastry", "chocolate", "biscuit", "cookie", "sweet", "jalebi", "gulab", "jamun", "rasgulla", "lassi", "butter", "ghee", "curd", "yogurt", "milk", "tea", "coffee", "bread", "butter", "jam", "honey", "cereal", "oats", "pasta", "noodles", "soup", "salad", "sandwich", "wrap", "taco", "burrito", "nachos", "sushi", "ramen", "dumplings", "curry", "steak", "chicken", "mutton", "fish", "seafood", "vegetable", "fruit", "snack", "appetizer", "starter", "main course", "dessert", "beverage", "drink", "alcohol", "beer", "wine", "cocktail", "whiskey", "vodka", "rum", "tequila", "gin", "brandy", "champagne", "mocktail", "smoothie", "shake", "milkshake", "energy drink", "sports drink", "water bottle", "mineral water", "sparkling water", "flavored water", "juice box", "fruit juice", "vegetable juice", "detox drink", "herbal tea", "green tea", "black tea", "white tea", "oolong tea", "chai latte", "matcha", "espresso", "cappuccino", "latte", "mocha", "americano", "macchiato", "frappuccino", "iced coffee", "cold brew", "nitro coffee", "coffee bean", "coffee shop", "cafe", "bakery", "restaurant", "diner", "fast food", "takeout", "delivery", "catering", "buffet", "brunch", "happy hour", "food truck", "street food","khana" , "paani" , "khany" , "pani"]
    for k in food_keywords:
        if k in desc:
            return "Food"

    # Water / Bottle
    water_keywords = ["cig","bottle", "paani", "water","tissue","napkin","toilet paper","sanitary","hygiene","cleaning","detergent","soap","shampoo","conditioner","toothpaste","toothbrush","mouthwash","floss","razor","shaving cream","deodorant","perfume","cologne","lotion","cream","ointment","bandage","first aid","medicine","vitamin","supplement","healthcare","pharmacy","drugstore","grocery","supermarket","mart","store","shop","convenience store","retail","wholesale","bulk","discount","sale","offer","coupon","deal","bargain","clearance","inventory","stock","supply","demand","logistics","delivery","shipping","transportation","freight","cargo","warehouse","storage","distribution","supply chain","procurement","purchasing","acquisition","vendor","supplier","manufacturer","producer","factory","plant","industry","business","enterprise","company","corporation","firm","organization","institution","agency","bureau","department","division","section","unit","team","group","committee","board","council","association","society","club","community","network","platform","system","infrastructure","facility","equipment","machinery","tool","device","gadget","appliance","instrument","utensil","container","package","box","bag","carton","crate","pallet","shipment","parcel","mail","post","courier","express","overnight","priority","standard","economy","international","domestic","local","regional","national","global","worldwide","universal","unlimited","subscription","membership","loyalty","reward","points","cashback","rebate","refund","return","exchange","warranty","guarantee","insurance","coverage","claim","policy","premium","deductible","copay","out-of-pocket","benefit","service","support","help","assistance","customer","client","user","consumer","buyer","shopper","purchaser","investor","shareholder","stakeholder","partner","affiliate","sponsor","advertiser","marketer","promoter","influencer","ambassador","representative","agent","broker","consultant","advisor","expert","specialist","professional","technician","engineer","scientist","researcher","analyst","developer","programmer","coder","designer","artist","creator","innovator","entrepreneur","founder","ceo","cto","cfo","coo"]
    for k in water_keywords:
        if k in desc:
            return "Utilities"

    # Transport
    transport_keywords = ["ticket", "bus", "train", "uber", "car", "riksha", "kiraya", "taxi", "fuel", "petrol", "diesel", "metro", "cab", "fare", "travel", "journey", "ride", "trip", "commute", "vehicle", "bike", "motorcycle", "scooter", "bicycle", "cycle", "parking", "toll", "highway", "road", "bridge", "flyover", "airport", "flight", "airline", "luggage", "baggage", "ticketing", "reservation", "booking", "itinerary", "destination", "route", "map", "navigation", "gps", "traffic", "congestion", "delay", "cancellation", "reschedule", "upgrade", "downgrade", "class", "seat", "window seat", "aisle seat", "meal preference", "special assistance", "disability accommodation", "infant", "child", "adult", "senior", "group", "family", "business", "economy", "first class", "premium", "lounge", "check-in", "boarding", "security", "custom"]
    for k in transport_keywords:
        if k in desc:
            return "Transport"

    # Utilities
    utility_keywords = ["electric", "bijli", "gas", "internet", "bill"]
    for k in utility_keywords:
        if k in desc:
            return "Utilities"

    return "Other"

# ---------------- ROUTES ----------------
@app.route("/")
def index():
    groups = Group.query.all()
    return render_template("index.html", groups=groups)


@app.route("/create_group", methods=["POST"])
def create_group():
    name = request.form["name"].strip()
    if not name:
        flash("Group name cannot be empty!", "warning")
        return redirect(url_for("index"))

    code = str(uuid.uuid4())[:8]
    g = Group(name=name, code=code)
    db.session.add(g)
    db.session.commit()

    # add default member
    db.session.add(Member(name="Default Member", group=g))
    db.session.commit()

    flash(f"Group '{name}' created!", "success")
    return redirect(url_for("group_view", code=code))


@app.route("/group/<code>")
def group_view(code):
    g = Group.query.filter_by(code=code).first_or_404()

    balances, settlements = calculate_balances_and_settlements(g)
    expenses = [{
        "id": e.id,
        "desc": e.description,
        "payer_name": e.payer.name,
        "amount": float(e.amount),
        "category": e.category or "Other",
        "created_at": e.created_at
    } for e in g.expenses]

    insights, summary_line = get_monthly_insights(g)

    return render_template(
        "group.html",
        group=g, members=g.members, expenses=expenses,
        balances=balances, settlements=settlements,
        monthly_insights=insights, monthly_summary=summary_line
    )


@app.route("/group/<code>/add_member", methods=["POST"])
def add_member(code):
    g = Group.query.filter_by(code=code).first_or_404()
    name = request.form["name"].strip()
    if not name:
        flash("Member name cannot be empty.", "warning")
    else:
        db.session.add(Member(name=name, group=g))
        db.session.commit()
        flash(f"Member '{name}' added.", "success")
    return redirect(url_for("group_view", code=code))


@app.route("/group/<code>/add_expense", methods=["POST"])
def add_expense(code):
    g = Group.query.filter_by(code=code).first_or_404()
    desc = request.form["description"]
    amount = float(request.form["amount"])
    payer_id = int(request.form["payer_id"])
    category = request.form.get("category", "").strip()

    # auto categorize if empty or "Other"
    if not category or category == "Other":
        category = auto_categorize(desc)

    anomaly, threshold = detect_anomaly(g, category, amount)
    if anomaly:
        flash(f"⚠️ Unusual {category} expense detected: Rs.{amount}. Threshold ≈ Rs.{threshold:.2f}", "warning")

    db.session.add(Expense(description=desc, amount=amount,
                           category=category, group=g, payer_id=payer_id))
    db.session.commit()
    flash("Expense added successfully!", "success")
    return redirect(url_for("group_view", code=code))


@app.route("/group/<code>/update_member/<int:mid>", methods=["POST"])
def update_member(code, mid):
    g = Group.query.filter_by(code=code).first_or_404()
    member = Member.query.get_or_404(mid)
    new_name = request.form["name"].strip()
    if new_name:
        member.name = new_name
        db.session.commit()
        flash("Member updated successfully.", "success")
    return redirect(url_for("group_view", code=code))


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
