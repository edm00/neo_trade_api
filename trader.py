import time
import logging
import os
import datetime
import math
from neo_api_client import NeoAPI
from neo_api_client.exceptions import OpenApiException 
from dotenv import load_dotenv # Used for loading .env file locally

# --- Global Configuration (Index Tokens) ---
# NOTE: These tokens are for reference. Always verify the current tokens from Neo's Scrip Master API.
INDEX_TOKENS = {
    "NIFTY": "45258",     # Example NSE token for NIFTY 50 INDEX
    "BANKNIFTY": "26000", # Example NSE token for BANK NIFTY INDEX
}

# --- Logging Setup ---
logging.basicConfig(level=logging.INFO, format='%(asctime)s | %(levelname)s | %(message)s')
logger = logging.getLogger(__name__)

class NeoAlgoTrader:
    """
    A class-based algorithmic trading system for Kotak Neo API.
    Implemented using the explicit totp_login -> totp_validate authentication flow.
    """
    def __init__(self, index_name: str, lot_size: int, sl_percent: float, target_percent: float, trade_environment: str = 'uat'):
        """
        Initializes the trading client and sets up the trading parameters.
        """
        # Load environment variables from .env file (for local use)
        load_dotenv()
        
        self.index_name = index_name.upper()
        self.lot_size = lot_size
        self.sl_percent = sl_percent
        self.target_percent = target_percent
        self.trade_environment = trade_environment
        
        # Fixed Trading Parameters
        self.OPTION_TYPE = "CE"            
        self.STRIKE_SELECTION = 0          
        self.PRODUCT_TYPE = "MIS"          
        self.TRANSACTION_TYPE = "BUY"      
        self.EXCHANGE_SEGMENT = "NFO"      
        
        # Daily Limits
        self.DAILY_TARGET_AMOUNT = 100.00
        self.DAILY_STOP_LOSS_AMOUNT = 100.00
        self.current_daily_pnl = 0.0

        self.client = self._initialize_client()

    def _initialize_client(self) -> NeoAPI | None:
        """Initializes the NeoAPI client using consumer key and environment."""
        try:
            consumer_key = os.environ.get('CONSUMER_KEY')
            
            # Sanitize key value by stripping whitespace
            if consumer_key:
                consumer_key = consumer_key.strip()
                
            if not consumer_key:
                 raise KeyError("CONSUMER_KEY (API Access Token) not found. Check your .env file.")

            logger.info(f"Initializing NeoAPI client in '{self.trade_environment}' environment.")
            
            return NeoAPI(
                consumer_key=consumer_key,
                environment=self.trade_environment,
                    access_token = None,
                    neo_fin_key = "neotradeapi"
            )
        except KeyError as e:
            logger.critical(f"Missing required credential: {e}")
            return None
        except Exception as e:
            # Catching generic error in case the API init fails for other reasons
            logger.critical(f"Error initializing NeoAPI: {e}")
            return None

    def _login(self) -> bool:
        """
        Performs the 2-step authentication using totp_login and totp_validate.
        Checks for success using the nested 'data'->'status' structure.
        """
        if not self.client:
            return False

        try:
            mobile = os.environ.get('MOBILE_NUMBER')
            ucc = os.environ.get('UCC')

            if not all([mobile, ucc]):
                logger.error("Missing MOBILE_NUMBER or UCC in environment variables.")
                return False

            # --- Step 1: TOTP Login ---
            logger.info("Starting Step 1: TOTP Login.")
            totp_value = input("🚨 Enter current 6-digit TOTP (from Authenticator app): ")
            
            login_response = self.client.totp_login(
                mobile_number=mobile, 
                ucc=ucc, 
                totp=totp_value
            )
            
            # FIX: Check for nested status inside 'data'
            login_status = login_response.get('data', {}).get('status')
            
            if login_status != "success":
                 # Assuming message might be in 'data' or top-level, or handled by OpenApiException
                 message = login_response.get('data', {}).get('message', 'Unknown error')
                 logger.error(f"TOTP Login failed: {message}")
                 return False

            # --- Step 2: MPIN Validate ---
            logger.info("Starting Step 2: MPIN Validation.")
            mpin_value = input("🔑 Enter 6-digit MPIN: ")
            
            validate_response = self.client.totp_validate(mpin=mpin_value)

            # FIX: Check for nested status inside 'data'
            validate_status = validate_response.get('data', {}).get('status')

            if validate_status == "success":
                logger.info("✅ Full Trading Session Established.")
                return True
            else:
                message = validate_response.get('data', {}).get('message', 'Unknown error')
                logger.error(f"MPIN Validation failed: {message}")
                return False
                
        except OpenApiException as e: 
            logger.error(f"API Login Error: {e}")
            return False
        except Exception as e:
            logger.error(f"Authentication Process Error: {e}")
            return False

    def _get_next_weekly_expiry(self) -> str:
        """Calculates the next weekly expiry date (typically Thursday)."""
        today = datetime.date.today()
        # Wednesday (2) + 1 day = Thursday (3). If today is Thursday (3), days_to_expiry is 0, so it wraps to 7 days for next week.
        days_to_expiry = (3 - today.weekday() + 7) % 7 
        if days_to_expiry == 0:
            days_to_expiry = 7
            
        next_expiry = today + datetime.timedelta(days=days_to_expiry)
        # Format example: 25JAN24
        return next_expiry.strftime("%d%b%y").upper()

    # def _get_dynamic_symbol(self) -> str:
    #     """
    #     Finds the ATM or ITM option symbol based on the current spot price, 
    #     using client.quotes and client.search_scrip.
    #     """
    #     try:
    #         index_token = INDEX_TOKENS.get(self.index_name)
    #         if not index_token:
    #             logger.error(f"Index '{self.index_name}' token not defined in map.")
    #             return ""
                
    #         # Need to prefix token for quotes API
    #         quotes_token_format = f"NFO|{index_token}" if self.EXCHANGE_SEGMENT == "NFO" else index_token
            
    #         quotes_data = self.client.quotes(instrument_tokens=[quotes_token_format])
    #         # Assuming 'data' is a list of dictionaries, and we take the first one
    #         spot_price = float(quotes_data['data'][0].get('last_price', 0.0))

    #         if spot_price <= 0:
    #             raise ValueError(f"Could not fetch valid spot price for {self.index_name}.")

    #         # Calculate the nearest strike price
    #         strike_step = 100.0 if self.index_name == "BANKNIFTY" else 50.0
    #         atm_strike = round(spot_price / strike_step) * strike_step
            
    #         # Adjust strike based on ITM/OTM selection (STRIKE_SELECTION)
    #         if self.OPTION_TYPE == "CE":
    #             # For CE, subtract steps to go ITM (lower strike)
    #             final_strike = atm_strike - (self.STRIKE_SELECTION * strike_step)
    #         else: # PE
    #             # For PE, add steps to go ITM (higher strike)
    #             final_strike = atm_strike + (self.STRIKE_SELECTION * strike_step)
            
    #         final_strike = int(final_strike)
    #         expiry_date_str = self._get_next_weekly_expiry()
            
    #         # Search Scrip for Symbol (using client.search_scrip)
    #         search_result = self.client.search_scrip(
    #             exchange_segment=self.EXCHANGE_SEGMENT,
    #             symbol=self.index_name,
    #             expiry=expiry_date_str,
    #             option_type=self.OPTION_TYPE,
    #             strike_price=str(final_strike)
    #         )
            
    #         if search_result and search_result.get('data'):
    #             # Assuming the first matching scrip is the correct one
    #             final_trading_symbol = search_result['data'][0].get('tsym')
    #             if final_trading_symbol:
    #                 logger.info(f"✅ Symbol Found: {final_trading_symbol} (Spot: {spot_price:.2f}, Strike: {final_strike})")
    #                 return final_trading_symbol
                
    #         logger.warning(f"⚠️ Search failed for Strike {final_strike} / Expiry {expiry_date_str}.")
    #         return ""

    #     except Exception as e:
    #         logger.error(f"Error in dynamic symbol finder: {e}")
    #         return ""
    def _get_dynamic_symbol(self) -> str:
            """
            Auto-discovers the correct option symbol:
            1. Fetch live spot from quotes()
            2. Fetch option chain for that index
            3. Determine strike using ATM/ITM rules
            4. Find correct CE/PE instrument from chain
            """

            try:
                index_token = INDEX_TOKENS.get(self.index_name)
                print("Index Token:", index_token)

                if not index_token:
                    logger.error(f"Index '{self.index_name}' token missing.")
                    return ""

                # -----------------------------
                # 1️⃣ GET LIVE SPOT PRICE (quotes API)
                # -----------------------------
                quotes = self.client.quotes(instrument_tokens=[f"NFO|{index_token}"])
                print("\nRAW QUOTES:", quotes)

                if not isinstance(quotes, dict) or "data" not in quotes:
                    raise ValueError(f"quotes(): Unexpected format => {quotes}")

                quote_item = quotes["data"][0]
                spot = float(quote_item.get("last_price", 0))
                print("SPOT PRICE:", spot)

                if spot <= 0:
                    raise ValueError("Spot price missing or invalid.")

                # -----------------------------
                # 2️⃣ GET OPTION CHAIN (API-based strike fetch)
                # -----------------------------
                expiry = self._get_next_weekly_expiry()
                print("EXPIRY:", expiry)

                chain = self.client.get_option_chain(
                    exchange_segment="NFO",
                    symbol=self.index_name,
                    expiry=expiry
                )

                print("\nRAW OPTION CHAIN:", chain)
                logger.debug(f"Option Chain: {chain}")

                if not isinstance(chain, dict) or "data" not in chain:
                    raise ValueError(f"Option chain format unexpected => {chain}")

                chain_list = chain["data"]

                # Extract all strike prices (clean from API)
                available_strikes = sorted(list(set([float(x["strike"]) for x in chain_list])))

                print("AVAILABLE STRIKES:", available_strikes)

                # -----------------------------
                # 3️⃣ CALCULATE ATM + ITM STRIKE
                # -----------------------------
                # Find closest strike from API (ATM)
                atm_strike = min(available_strikes, key=lambda x: abs(x - spot))

                # Apply ITM/OTM selection
                if self.OPTION_TYPE == "CE":
                    # ITM = lower
                    final_strike = atm_strike - (self.STRIKE_SELECTION * (available_strikes[1] - available_strikes[0]))
                else:  # PE
                    # ITM = higher
                    final_strike = atm_strike + (self.STRIKE_SELECTION * (available_strikes[1] - available_strikes[0]))

                # Convert to int if needed
                final_strike = int(final_strike)

                print("FINAL STRIKE:", final_strike)

                # -----------------------------
                # 4️⃣ MATCH SYMBOL FROM CHAIN
                # -----------------------------
                filtered = [
                    x for x in chain_list
                    if int(float(x["strike"])) == final_strike and x["option_type"] == self.OPTION_TYPE
                ]

                print("\nFILTERED CHAIN MATCH:", filtered)

                if not filtered:
                    raise ValueError(f"No matching strike CE/PE found for strike={final_strike}")

                symbol = filtered[0]["tradingsymbol"]
                print("FINAL SYMBOL:", symbol)

                logger.info(f"✔ Symbol Found: {symbol} | Spot: {spot} | Strike: {final_strike}")
                return symbol

            except Exception as e:
                logger.error(f"Dynamic symbol error: {e}")
                print("ERROR:", e)
                return ""



    def _place_order(self, symbol: str, txn_type: str, order_type: str) -> dict:
        """Places a single order using client.place_order."""
        params = {
            "exchange_segment": self.EXCHANGE_SEGMENT,
            "product": self.PRODUCT_TYPE,
            "transaction_type": txn_type, 
            "order_type": order_type, 
            "quantity": self.lot_size,
            "validity": "DAY", 
            "trading_symbol": symbol,
            "tag": "AlgoTest"
        }
        
        try:
            response = self.client.place_order(**params)
            return response
        except OpenApiException as e: # Using the corrected exception class
            logger.error(f"Order Placement failed for {symbol}: {e}")
            return {"status": "Error", "message": str(e)}
        except Exception as e:
             logger.error(f"Order Placement failed for {symbol} (Generic Error): {e}")
             return {"status": "Error", "message": str(e)}

    def _square_off(self, symbol: str) -> dict:
        """Places a market order to square off the current long/short position."""
        exit_txn_type = "SELL" if self.TRANSACTION_TYPE == "BUY" else "BUY"
        logger.warning(f"Placing SQUARE OFF order ({exit_txn_type}) for {symbol} at MKT price.")
        return self._place_order(symbol, exit_txn_type, "MKT")

    def _get_current_day_pnl(self) -> float:
        """Fetches MTM P&L for all open Intraday positions using client.positions."""
        try:
            positions = self.client.positions()
            total_mtm = 0.0
            
            for pos in positions.get('data', []):
                # Filter by MIS product type and non-zero net quantity
                if pos.get('prd') == self.PRODUCT_TYPE and float(pos.get('netqty', 0)) != 0:
                    # M2M is Mark to Market P&L
                    total_mtm += float(pos.get('m2m', 0))
            
            return total_mtm
        except Exception as e:
            logger.error(f"Error fetching PNL: {e}")
            return self.current_daily_pnl 

    def run_session(self, max_trades: int = 5):
        """
        The main trading loop. Executes trades until daily limits are hit or max trades reached.
        """
        if not self.client or not self._login():
            logger.critical("Session failed to initialize or login. Aborting trading session.")
            return
            
        trade_count = 0
        # Get actual PNL from the day if the session was restarted
        self.current_daily_pnl = self._get_current_day_pnl()
        
        logger.info(f"Daily Session Start. Max Trades: {max_trades}. Initial PNL: ₹{self.current_daily_pnl:,.2f}")

        while (self.current_daily_pnl < self.DAILY_TARGET_AMOUNT and 
               self.current_daily_pnl > -self.DAILY_STOP_LOSS_AMOUNT and 
               trade_count < max_trades):
            
            trade_symbol = self._get_dynamic_symbol()
            if not trade_symbol:
                logger.error("Could not find tradable option symbol. Pausing for 60s.")
                time.sleep(60)
                continue
                
            trade_count += 1
            logger.info(f"\n--- Starting Trade #{trade_count} for {trade_symbol} ---")

            try:
                # 1. Fetch LTP for Calculation (client.quotes)
                quotes_token_format = f"{self.EXCHANGE_SEGMENT}|{trade_symbol}"
                quote_data = self.client.quotes(instrument_tokens=[quotes_token_format])
                entry_ltp = float(quote_data['data'][0].get('last_price', 0.0))

                if entry_ltp <= 0:
                    logger.error("LTP is zero. Cannot calculate SL/Target. Skipping trade.")
                    time.sleep(5)
                    continue
                    
                target_price = round(entry_ltp * (1 + self.target_percent), 2)
                stop_loss_price = round(entry_ltp * (1 - self.sl_percent), 2)
                
                logger.info(f"Entry LTP: {entry_ltp:.2f} | Target Price: {target_price:.2f} | SL Price: {stop_loss_price:.2f}")

                # 2. Place Entry Order (client.place_order)
                order_response = self._place_order(trade_symbol, self.TRANSACTION_TYPE, "MKT")
                # The Neo API SDK returns a dict, typically checking 'stat'
                if order_response.get('stat') != "Ok": 
                    logger.error(f"Entry order failed: {order_response.get('rejRsn', 'Unknown rejection')}. Skipping monitoring.")
                    time.sleep(5)
                    continue
                
                logger.info(f"Entry order placed (ID: {order_response.get('nOrdNo')}). Starting monitor loop.")
                time.sleep(5) 

            except Exception as e:
                 logger.error(f"Error during entry phase: {e}. Skipping monitoring.")
                 time.sleep(5)
                 continue

            # 3. Monitor Loop: Check for SL, Target, or Daily SL/Target
            position_closed = False
            while not position_closed:
                time.sleep(5) 

                quotes_token_format = f"{self.EXCHANGE_SEGMENT}|{trade_symbol}"
                quote_data = self.client.quotes(instrument_tokens=[quotes_token_format])
                current_ltp = float(quote_data['data'][0].get('last_price', entry_ltp))

                is_target_hit = current_ltp >= target_price
                is_sl_hit = current_ltp <= stop_loss_price

                if is_target_hit or is_sl_hit:
                    if is_target_hit:
                        logger.warning(f"🎯 TARGET HIT! Closing position at {current_ltp:.2f}.")
                    else:
                        logger.error(f"🛑 STOP LOSS HIT! Closing position at {current_ltp:.2f}.")
                        
                    self._square_off(trade_symbol)
                    position_closed = True

                else:
                    # Update Daily P&L and check limit
                    self.current_daily_pnl = self._get_current_day_pnl()
                    
                    if self.current_daily_pnl <= -self.DAILY_STOP_LOSS_AMOUNT:
                        logger.critical(f"❌ DAILY STOP LOSS REACHED! PnL: ₹{self.current_daily_pnl:,.2f}. Exiting session.")
                        self._square_off(trade_symbol) 
                        return 
                    
                    logger.info(f"LTP: {current_ltp:.2f} | PnL Check: Monitoring... Daily PnL: ₹{self.current_daily_pnl:,.2f}")
                
            # Post-trade P&L check to ensure target hit detection is immediate
            self.current_daily_pnl = self._get_current_day_pnl()
            if self.current_daily_pnl >= self.DAILY_TARGET_AMOUNT:
                logger.critical(f"✅ DAILY TARGET REACHED! PnL: ₹{self.current_daily_pnl:,.2f}. Exiting session.")
                break
            
            logger.info("Trade closed. Waiting 10 seconds before starting the next trade...")
            time.sleep(10)

        logger.info("Daily trading session complete.")
        try:
            self.client.logout()
            logger.info("Successfully logged out.")
        except Exception:
            logger.warning("Could not explicitly log out.")


# --- EXAMPLE USAGE ---

if __name__ == "__main__":
    
    # IMPORTANT: Ensure your .env file has the correct credentials:
    # CONSUMER_KEY, MOBILE_NUMBER, UCC
    
    trader = NeoAlgoTrader(
        index_name="NIFTY",           # Trading NIFTY options
        lot_size=50,                  # NIFTY lot size
        sl_percent=0.30,              # 30% stop loss on premium
        target_percent=0.50,          # 50% target on premium
        trade_environment='uat'       # Use 'prod' for live trading
    )
    
    # This will attempt to run up to 2 trades before stopping
    trader.run_session(max_trades=2)