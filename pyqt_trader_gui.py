"""
pyqt_trader_gui.py

PyQt5 GUI for NeoAlgoTrader (Kotak Neo API).

Place this file in the same folder as your trader.py (which must
define the NeoAlgoTrader class exactly as in your code).

Usage:
    python pyqt_trader_gui.py
"""

import sys
import time
import json
import traceback
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QComboBox, QLineEdit, QTextEdit, QMessageBox, QSpinBox
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from dotenv import load_dotenv
import os
from PyQt5.QtWidgets import QInputDialog

# Load local .env if present
load_dotenv()

# Import your trader class (ensure trader.py is available and imports NeoAPI and exceptions)
try:
    from trader import NeoAlgoTrader
except Exception as e:
    print("Could not import trader.py. Ensure trader.py is in the same folder and defines NeoAlgoTrader.")
    raise

# ---------- Helper: Normalize API responses ----------
def normalize_api_response(resp):
    """
    Defensive parser for API responses that might be:
    - dict with 'data' key that's a list/dict
    - a list
    - a JSON string
    - etc.
    Returns a dict or list where possible.
    """
    if resp is None:
        return {}
    if isinstance(resp, str):
        try:
            return json.loads(resp)
        except Exception:
            return {"raw": resp}
    if isinstance(resp, (list, dict)):
        return resp
    # Fallback, try to cast to dict
    try:
        return dict(resp)
    except Exception:
        return {"raw": str(resp)}

# ---------- Worker Threads ----------
class PollLTPThread(QThread):
    ltp_signal = pyqtSignal(float)
    error_signal = pyqtSignal(str)
    symbol_signal = pyqtSignal(str)

    def __init__(self, trader, interval=3):
        super().__init__()
        self.trader = trader
        self.interval = interval
        self.running = True
        self.current_symbol = ""

    def run(self):
        while self.running:
            try:
                # Determine current tradable symbol (safe)
                symbol = ""
                try:
                    symbol = self.trader._get_dynamic_symbol()
                except Exception as e:
                    # pass through; will attempt quotes if symbol set
                    symbol = ""
                if symbol:
                    self.current_symbol = symbol
                    self.symbol_signal.emit(symbol)

                    # Build quotes token and call API
                    try:
                        quotes_token_format = f"{self.trader.EXCHANGE_SEGMENT}|{symbol}"
                        quotes_data = self.trader.client.quotes(instrument_tokens=[quotes_token_format])
                        qnorm = normalize_api_response(quotes_data)
                        # qnorm may be dict with 'data' key or a list
                        if isinstance(qnorm, dict) and 'data' in qnorm:
                            data_list = qnorm['data']
                        elif isinstance(qnorm, list):
                            data_list = qnorm
                        else:
                            data_list = []
                        ltp = None
                        if isinstance(data_list, list) and len(data_list) > 0:
                            first = data_list[0]
                            # first may be dict
                            if isinstance(first, dict):
                                ltp_val = first.get('last_price') or first.get('ltp') or first.get('lastTradedPrice') or first.get('lastPrice')
                                if ltp_val is not None:
                                    ltp = float(ltp_val)
                        if ltp is None:
                            # Try top-level dict fallback
                            if isinstance(qnorm, dict):
                                ltp_val = qnorm.get('last_price') or qnorm.get('ltp')
                                if ltp_val is not None:
                                    ltp = float(ltp_val)
                        if ltp is not None:
                            self.ltp_signal.emit(ltp)
                        else:
                            self.error_signal.emit("Could not parse LTP from quotes response.")
                    except Exception as e:
                        self.error_signal.emit(f"Quotes error: {e}")
                else:
                    self.error_signal.emit("No tradable symbol found.")

            except Exception as e:
                self.error_signal.emit(f"LTP thread error: {e}\n{traceback.format_exc()}")

            for _ in range(int(self.interval * 2)):  # smaller sleep to allow responsive stop
                if not self.running:
                    break
                time.sleep(0.5)

    def stop(self):
        self.running = False
        self.wait(timeout=2000)


class PollPnlThread(QThread):
    pnl_signal = pyqtSignal(float)
    error_signal = pyqtSignal(str)

    def __init__(self, trader, interval=5):
        super().__init__()
        self.trader = trader
        self.interval = interval
        self.running = True

    def run(self):
        while self.running:
            try:
                pnl = self.trader._get_current_day_pnl()
                pnl = float(pnl)
                self.pnl_signal.emit(pnl)
            except Exception as e:
                self.error_signal.emit(f"PnL poll error: {e}")
            for _ in range(int(self.interval * 2)):
                if not self.running:
                    break
                time.sleep(0.5)

    def stop(self):
        self.running = False
        self.wait(timeout=2000)

# ---------- Main GUI ----------
class TraderGUI(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Kotak Neo - PyQt Trader")
        self.setGeometry(200, 200, 780, 520)

        self.trader = None
        self.ltp_thread = None
        self.pnl_thread = None
        self.current_symbol = ""
        self.logged_in = False

        self._build_ui()

    def _build_ui(self):
        main_layout = QVBoxLayout()

        # Top controls: login + index + params
        top_layout = QHBoxLayout()

        # Login group
        login_layout = QVBoxLayout()
        self.login_btn = QPushButton("Login (TOTP → MPIN)")
        self.login_btn.clicked.connect(self.handle_login)
        login_layout.addWidget(self.login_btn)
        self.login_status_label = QLabel("Not logged in")
        login_layout.addWidget(self.login_status_label)
        top_layout.addLayout(login_layout)

        # Index and params
        params_layout = QVBoxLayout()
        hl = QHBoxLayout()
        hl.addWidget(QLabel("Index:"))
        self.index_combo = QComboBox()
        self.index_combo.addItems(["NIFTY", "BANKNIFTY"])
        hl.addWidget(self.index_combo)
        params_layout.addLayout(hl)

        hl2 = QHBoxLayout()
        hl2.addWidget(QLabel("Lot Size:"))
        self.lot_spin = QSpinBox()
        self.lot_spin.setRange(1, 1000000)
        self.lot_spin.setValue(50)
        hl2.addWidget(self.lot_spin)

        hl2.addWidget(QLabel("SL%:"))
        self.sl_input = QLineEdit("0.30")
        self.sl_input.setFixedWidth(70)
        hl2.addWidget(self.sl_input)

        hl2.addWidget(QLabel("Target%:"))
        self.target_input = QLineEdit("0.50")
        self.target_input.setFixedWidth(70)
        hl2.addWidget(self.target_input)
        params_layout.addLayout(hl2)

        top_layout.addLayout(params_layout)

        # Manual order buttons
        order_btn_layout = QVBoxLayout()
        self.buy_btn = QPushButton("BUY MKT")
        self.buy_btn.setEnabled(False)
        self.buy_btn.clicked.connect(lambda: self.place_manual_order("BUY"))
        order_btn_layout.addWidget(self.buy_btn)

        self.sell_btn = QPushButton("SELL MKT")
        self.sell_btn.setEnabled(False)
        self.sell_btn.clicked.connect(lambda: self.place_manual_order("SELL"))
        order_btn_layout.addWidget(self.sell_btn)

        self.squareoff_btn = QPushButton("Square Off")
        self.squareoff_btn.setEnabled(False)
        self.squareoff_btn.clicked.connect(self.square_off_current)
        order_btn_layout.addWidget(self.squareoff_btn)

        top_layout.addLayout(order_btn_layout)

        main_layout.addLayout(top_layout)

        # Middle: LTP / Symbol / Order status / PnL
        middle_layout = QHBoxLayout()

        left_box = QVBoxLayout()
        left_box.addWidget(QLabel("Current Symbol:"))
        self.symbol_label = QLabel("-")
        left_box.addWidget(self.symbol_label)

        left_box.addWidget(QLabel("LTP:"))
        self.ltp_label = QLabel("-")
        self.ltp_label.setStyleSheet("font-weight:bold; font-size:16px;")
        left_box.addWidget(self.ltp_label)

        left_box.addWidget(QLabel("Daily P&L:"))
        self.pnl_label = QLabel("₹0.00")
        self.pnl_label.setStyleSheet("font-weight:bold; font-size:16px;")
        left_box.addWidget(self.pnl_label)

        middle_layout.addLayout(left_box)

        right_box = QVBoxLayout()
        right_box.addWidget(QLabel("Last Order Status:"))
        self.order_status_text = QTextEdit()
        self.order_status_text.setReadOnly(True)
        right_box.addWidget(self.order_status_text)

        middle_layout.addLayout(right_box)
        main_layout.addLayout(middle_layout)

        # Bottom: logs
        main_layout.addWidget(QLabel("Activity / Logs:"))
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setStyleSheet("background:#1e1e1e; color:#e6e6e6;")
        main_layout.addWidget(self.log_text)

        # Footer controls
        footer = QHBoxLayout()
        self.start_poll_btn = QPushButton("Start LTP & PnL Polling")
        self.start_poll_btn.setEnabled(False)
        self.start_poll_btn.clicked.connect(self.toggle_polling)
        footer.addWidget(self.start_poll_btn)

        self.logout_btn = QPushButton("Logout")
        self.logout_btn.setEnabled(False)
        self.logout_btn.clicked.connect(self.handle_logout)
        footer.addWidget(self.logout_btn)

        main_layout.addLayout(footer)

        self.setLayout(main_layout)

    # ---------- Logging helper ----------
    def log(self, msg):
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        self.log_text.append(f"[{ts}] {msg}")

    # ---------- Login flow ----------
    def handle_login(self):
        # Create trader object with chosen params (but don't start session)
        index_name = self.index_combo.currentText()
        try:
            lot_size = int(self.lot_spin.value())
            sl = float(self.sl_input.text())
            target = float(self.target_input.text())
        except Exception as e:
            QMessageBox.critical(self, "Invalid Input", "Please ensure Lot, SL and Target are valid numbers.")
            return

        # Create the trader object
        try:
            self.trader = NeoAlgoTrader(
                index_name=index_name,
                lot_size=lot_size,
                sl_percent=sl,
                target_percent=target,
                trade_environment=os.environ.get("TRADE_ENV", "uat")
            )
        except Exception as e:
            QMessageBox.critical(self, "Error", f"Could not create trader: {e}")
            return

        # GUI prompts for TOTP / MPIN
        totp, ok = QInputDialogGetText(self, "TOTP", "Enter 6-digit TOTP (from Authenticator):")
        if not ok:
            return
        mpin, ok2 = QInputDialogGetText(self, "MPIN", "Enter 6-digit MPIN:")
        if not ok2:
            return

        self.log("Attempting login...")
        # We'll use direct calls similar to your _login flow but avoid input() calls
        try:
            # Step 1: totp_login
            mobile = os.environ.get('MOBILE_NUMBER')
            ucc = os.environ.get('UCC')
            if not mobile or not ucc:
                QMessageBox.critical(self, "Env Error", "MOBILE_NUMBER or UCC is missing from environment variables.")
                return

            login_resp = self.trader.client.totp_login(mobile_number=mobile, ucc=ucc, totp=totp)
            lnorm = normalize_api_response(login_resp)
            status = None
            if isinstance(lnorm, dict):
                status = lnorm.get('data', {}).get('status') or lnorm.get('status')
            if status != "success":
                self.log(f"TOTP login failed: {lnorm}")
                QMessageBox.critical(self, "Login Failed", f"TOTP login failed: {lnorm}")
                return

            # Step 2: mpin validate
            validate_resp = self.trader.client.totp_validate(mpin=mpin)
            vnorm = normalize_api_response(validate_resp)
            vstatus = None
            if isinstance(vnorm, dict):
                vstatus = vnorm.get('data', {}).get('status') or vnorm.get('status')
            if vstatus != "success":
                self.log(f"MPIN validation failed: {vnorm}")
                QMessageBox.critical(self, "Login Failed", f"MPIN validation failed: {vnorm}")
                return

            self.logged_in = True
            self.login_status_label.setText("✅ Logged in")
            self.login_btn.setEnabled(False)
            self.logout_btn.setEnabled(True)
            self.start_poll_btn.setEnabled(True)
            self.buy_btn.setEnabled(True)
            self.sell_btn.setEnabled(True)
            self.squareoff_btn.setEnabled(True)
            self.log("Login successful. Polling can be started.")
            QMessageBox.information(self, "Logged In", "Authentication success. You can start polling & place orders.")

        except Exception as e:
            self.log(f"Login error: {e}")
            QMessageBox.critical(self, "Login error", f"Login error: {e}")

    def handle_logout(self):
        try:
            if self.trader and getattr(self.trader, "client", None):
                try:
                    self.trader.client.logout()
                except Exception:
                    pass
        finally:
            self.logged_in = False
            self.login_status_label.setText("Logged out")
            self.start_poll_btn.setEnabled(False)
            self.login_btn.setEnabled(True)
            self.logout_btn.setEnabled(False)
            self.buy_btn.setEnabled(False)
            self.sell_btn.setEnabled(False)
            self.squareoff_btn.setEnabled(False)
            self.stop_polling()
            self.log("Logged out.")

    # ---------- Polling ----------
    def toggle_polling(self):
        if self.ltp_thread and self.ltp_thread.isRunning():
            self.stop_polling()
            self.start_poll_btn.setText("Start LTP & PnL Polling")
        else:
            self.start_polling()
            self.start_poll_btn.setText("Stop LTP & PnL Polling")

    def start_polling(self):
        if not self.trader or not self.logged_in:
            QMessageBox.warning(self, "Not ready", "Please login first.")
            return

        # LTP thread
        self.ltp_thread = PollLTPThread(self.trader, interval=3)
        self.ltp_thread.ltp_signal.connect(self.on_new_ltp)
        self.ltp_thread.error_signal.connect(self.on_poll_error)
        self.ltp_thread.symbol_signal.connect(self.on_symbol_change)
        self.ltp_thread.start()

        # PnL thread
        self.pnl_thread = PollPnlThread(self.trader, interval=5)
        self.pnl_thread.pnl_signal.connect(self.on_new_pnl)
        self.pnl_thread.error_signal.connect(self.on_poll_error)
        self.pnl_thread.start()

        self.log("Started LTP & PnL polling.")
        self.start_poll_btn.setText("Stop LTP & PnL Polling")

    def stop_polling(self):
        if self.ltp_thread:
            try:
                self.ltp_thread.stop()
            except Exception:
                self.ltp_thread.running = False
            self.ltp_thread = None
        if self.pnl_thread:
            try:
                self.pnl_thread.stop()
            except Exception:
                self.pnl_thread.running = False
            self.pnl_thread = None
        self.log("Stopped polling.")

    def on_new_ltp(self, ltp: float):
        self.ltp_label.setText(f"{ltp:.2f}")
        self.log(f"LTP updated: {ltp:.2f}")

    def on_symbol_change(self, symbol: str):
        self.current_symbol = symbol
        self.symbol_label.setText(symbol)
        self.log(f"Using symbol: {symbol}")

    def on_new_pnl(self, pnl: float):
        self.pnl_label.setText(f"₹{pnl:,.2f}")
        self.log(f"PNL updated: ₹{pnl:,.2f}")

    def on_poll_error(self, err: str):
        self.log(f"Poll error: {err}")

    # ---------- Order actions ----------
    def place_manual_order(self, txn_type: str):
        # Place market order for current symbol
        if not self.trader or not self.logged_in:
            QMessageBox.warning(self, "Not ready", "Login first.")
            return
        if not self.current_symbol:
            QMessageBox.warning(self, "No symbol", "No trading symbol available. Start polling to fetch symbol.")
            return

        qty = int(self.lot_spin.value())
        order_type = "MKT"

        self.log(f"Placing {txn_type} market order for {self.current_symbol}, qty={qty} ...")
        try:
            # Update trader transaction type for square off logic if used later
            self.trader.TRANSACTION_TYPE = txn_type
            self.trader.lot_size = qty

            resp = self.trader._place_order(self.current_symbol, txn_type, order_type)
            rnorm = normalize_api_response(resp)
            # Show in UI
            pretty = json.dumps(rnorm, indent=2, default=str)
            self.order_status_text.setPlainText(pretty)
            if isinstance(rnorm, dict):
                stat = rnorm.get('stat') or rnorm.get('status') or rnorm.get('status_msg')
                if stat and str(stat).lower().startswith("ok"):
                    self.log(f"Order accepted: {rnorm.get('nOrdNo') or rnorm.get('orderId') or stat}")
                else:
                    rej = rnorm.get('rejRsn') or rnorm.get('message') or rnorm.get('reason')
                    self.log(f"Order response: {stat} / {rej}")
            else:
                self.log("Order response received.")
        except Exception as e:
            self.log(f"Error placing order: {e}\n{traceback.format_exc()}")
            QMessageBox.critical(self, "Order Error", str(e))

    def square_off_current(self):
        if not self.trader or not self.logged_in:
            QMessageBox.warning(self, "Not ready", "Login first.")
            return
        if not self.current_symbol:
            QMessageBox.warning(self, "No symbol", "No trading symbol available.")
            return

        self.log(f"Squaring off {self.current_symbol} ...")
        try:
            resp = self.trader._square_off(self.current_symbol)
            rnorm = normalize_api_response(resp)
            self.order_status_text.setPlainText(json.dumps(rnorm, indent=2, default=str))
            self.log("Square off order placed.")
        except Exception as e:
            self.log(f"Square off error: {e}")
            QMessageBox.critical(self, "Square off error", str(e))


# ---------- Small helper for input dialogs ----------
def QInputDialogGetText(parent, title, label):
    text, ok = QInputDialog.getText(parent, title, label)
    return text, ok


# ---------- App entrypoint ----------
def main():
    app = QApplication(sys.argv)
    win = TraderGUI()
    win.show()
    sys.exit(app.exec_())

if __name__ == "__main__":
    main()
